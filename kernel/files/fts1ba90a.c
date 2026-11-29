// SPDX-License-Identifier: GPL-2.0
/*
 * STMicroelectronics FTS1BA90A touchscreen driver.
 *
 * The register protocol comes from Samsung's GPL-2.0 downstream sec_ts/fts
 * driver for the Galaxy Tab S9 (SM-X710). Coordinate reporting, the
 * double-tap-to-wake gesture and an optical fingerprint (FOD) contact bridge
 * are implemented; the controller runs its factory-flashed firmware.
 */

#include <linux/delay.h>
#include <linux/i2c.h>
#include <linux/input.h>
#include <linux/input/mt.h>
#include <linux/input/touchscreen.h>
#include <linux/interrupt.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/pm_wakeup.h>
#include <linux/regulator/consumer.h>
#include <linux/sysfs.h>
#include <linux/unaligned.h>
#include <linux/wacom_wez01.h>

#define FTS_READ_DEVICE_ID		0x22
#define FTS_READ_FW_VERSION		0x24
#define FTS_SET_TOUCH_FUNCTION		0x30
#define FTS_READ_ONE_EVENT		0x60
#define FTS_READ_ALL_EVENT		0x61
#define FTS_CLEAR_ALL_EVENT		0x62
#define FTS_SET_SCAN_MODE		0xa0

/*
 * Low-power mode and the double-tap-to-wake gesture. The controller keeps
 * scanning with both rails up instead of powering down, which is what makes a
 * tap visible to a suspended system; the cost is standby current.
 */
#define FTS_SET_GET_OPMODE		0x31
#define FTS_WRITE_WAKEUP_GESTURE	0x39

#define FTS_OPMODE_NORMAL		0x00
#define FTS_OPMODE_LOWPOWER		0x01

/* The firmware's gesture configuration block ("sponge"). */
#define FTS_SPONGE_READ_WRITE		0xaa
#define FTS_SPONGE_NOTIFY		0xc0
#define FTS_SPONGE_OFFSET_MODE		0x00
#define FTS_MODE_PRESS			BIT(4)
#define FTS_MODE_DOUBLETAP_WAKEUP	BIT(5)

/*
 * Optical fingerprint (FOD) support in the same sponge block. The offsets,
 * the PRESS mode bit and the gesture ids follow Samsung's common sec_input
 * layout, as already used by the SM-X910 Goodix FOD bridge. They are NOT yet
 * confirmed against Samsung's SM-X810 stm_ts source or on the device.
 */
#define FTS_SPONGE_OFFSET_PRESS_PROPERTY	0x14
#define FTS_SPONGE_OFFSET_FOD_RECT	0x4b
#define FTS_SPONGE_DATA_MAX		8

#define FTS_WAKEUP_GESTURE_DOUBLETAP	0x02

#define FTS_CHIP_ID0			0x39
#define FTS_CHIP_ID1			0x36

/* FTS_SET_TOUCH_FUNCTION bits */
#define FTS_TOUCHTYPE_TOUCH		BIT(0)
#define FTS_TOUCHTYPE_PALM		BIT(5)
#define FTS_TOUCHTYPE_WET		BIT(6)

#define FTS_SCAN_MODE_OFF		0x00
#define FTS_SCAN_MODE_MS_SS		0x01

#define FTS_EVENT_SIZE			16
#define FTS_FIFO_MAX			32

/* event id in byte 0 bits [1:0] */
#define FTS_EV_COORDINATE		0
#define FTS_EV_STATUS			1
#define FTS_EV_GESTURE			2

/*
 * A gesture frame is only a double tap to wake when all four fields agree.
 * Low-power mode keeps scanning, so other gesture ids (AOD double tap, single
 * tap, swipe up) reach us too and must not wake anything.
 */
#define FTS_GESTURE_SAMSUNG_FEATURE	1
#define FTS_SPONGE_EVENT_DOUBLETAP	1
#define FTS_SPONGE_EVENT_PRESS		3
#define FTS_GESTURE_ID_DOUBLETAP_WAKEUP	1

/* gesture id (byte 1) of an FOD (sponge PRESS) gesture event */
#define FTS_FOD_EVENT_PRESS		1
#define FTS_FOD_EVENT_RELEASE		2
#define FTS_FOD_EVENT_OUT		3
#define FTS_FOD_EVENT_VI		4

#define FTS_EV_ERROR_REPORT		0xf3

/* status event: stype in byte 0 bits [5:2], id in byte 1 */
#define FTS_STATUS_TYPE_INFO		2
#define FTS_INFO_READY			0x00

/* coordinate event: action in byte 0 bits [7:6] */
#define FTS_ACTION_PRESS		1
#define FTS_ACTION_MOVE			2
#define FTS_ACTION_RELEASE		3

/* touch type from byte 6 bits [7:6] and byte 7 bits [7:6] */
#define FTS_TTYPE_NORMAL		0
#define FTS_TTYPE_GLOVE			3
#define FTS_TTYPE_PALM			5
#define FTS_TTYPE_WET			6

#define FTS_MAX_FINGERS			10
#define FTS_MAX_X			1751
#define FTS_MAX_Y			2799
#define FTS_MAX_PRESSURE		63

enum fts1ba90a_fod_state {
	FTS_FOD_IDLE,
	FTS_FOD_PRESSED,
	FTS_FOD_RELEASED,
	FTS_FOD_OUT,
	FTS_FOD_VI,
};

struct fts1ba90a {
	struct i2c_client *client;
	struct input_dev *input;
	struct touchscreen_properties prop;
	struct regulator *avdd;
	struct regulator *vddio;
	bool dtw_enabled;	/* user toggle; the gesture is armed per suspend */
	bool lpm_suspended;	/* suspended with rails up and the gesture armed */

	/* Serializes sponge writes, FOD state and suppressed touch slots. */
	struct mutex fod_lock;
	u8 sponge_mode;		/* last mode byte written to the sponge */
	bool fod_enabled;
	bool fod_rect_valid;
	u8 fod_property;
	u16 fod_rect[4];	/* left top right bottom, raw controller coords */
	unsigned long fod_suppressed_slots;
	enum fts1ba90a_fod_state fod_state;
	u16 fod_x;
	u16 fod_y;
	u64 fod_sequence;

	u8 events[FTS_FIFO_MAX * FTS_EVENT_SIZE];
};

static int fts1ba90a_write(struct fts1ba90a *ts, const u8 *cmd, int len)
{
	int ret;

	ret = i2c_master_send(ts->client, cmd, len);
	if (ret < 0)
		return ret;
	if (ret != len)
		return -EIO;

	return 0;
}

static int fts1ba90a_read(struct fts1ba90a *ts, const u8 *cmd, int cmdlen,
			  u8 *buf, int len)
{
	struct i2c_msg msgs[] = {
		{
			.addr = ts->client->addr,
			.len = cmdlen,
			.buf = (u8 *)cmd,
		}, {
			.addr = ts->client->addr,
			.flags = I2C_M_RD,
			.len = len,
			.buf = buf,
		},
	};
	int ret;

	ret = i2c_transfer(ts->client->adapter, msgs, ARRAY_SIZE(msgs));
	if (ret < 0)
		return ret;
	if (ret != ARRAY_SIZE(msgs))
		return -EIO;

	return 0;
}

/*
 * After reset the firmware queues an information/ready status event.
 * Poll the event FIFO until it shows up; the downstream driver allows
 * about three seconds.
 */
static int fts1ba90a_wait_for_ready(struct fts1ba90a *ts)
{
	u8 cmd = FTS_READ_ONE_EVENT;
	u8 ev[FTS_EVENT_SIZE];
	int retry, ret;

	for (retry = 0; retry < 100; retry++) {
		ret = fts1ba90a_read(ts, &cmd, 1, ev, sizeof(ev));
		if (ret)
			return ret;

		if ((ev[0] & 0x3) == FTS_EV_STATUS &&
		    ((ev[0] >> 2) & 0xf) == FTS_STATUS_TYPE_INFO &&
		    ev[1] == FTS_INFO_READY)
			return 0;

		if (ev[0] == FTS_EV_ERROR_REPORT)
			dev_err(&ts->client->dev, "error event: %*ph\n", 8, ev);

		msleep(20);
	}

	return -ETIMEDOUT;
}

static int fts1ba90a_reset(struct fts1ba90a *ts)
{
	static const u8 sysreset[] = { 0xfa, 0x20, 0x00, 0x00, 0x24, 0x81 };
	int ret;

	ret = fts1ba90a_write(ts, sysreset, sizeof(sysreset));
	if (ret)
		return ret;

	usleep_range(10000, 11000);

	return fts1ba90a_wait_for_ready(ts);
}

static int fts1ba90a_sense_on(struct fts1ba90a *ts)
{
	u8 cmd[3];
	int ret;

	cmd[0] = FTS_SET_TOUCH_FUNCTION;
	cmd[1] = FTS_TOUCHTYPE_TOUCH | FTS_TOUCHTYPE_PALM | FTS_TOUCHTYPE_WET;
	cmd[2] = 0;
	ret = fts1ba90a_write(ts, cmd, 3);
	if (ret)
		return ret;

	cmd[0] = FTS_CLEAR_ALL_EVENT;
	ret = fts1ba90a_write(ts, cmd, 1);
	if (ret)
		return ret;

	cmd[0] = FTS_SET_SCAN_MODE;
	cmd[1] = 0x00;
	cmd[2] = FTS_SCAN_MODE_MS_SS;
	ret = fts1ba90a_write(ts, cmd, 3);
	if (ret)
		return ret;

	msleep(50);

	return 0;
}

static int fts1ba90a_start(struct fts1ba90a *ts)
{
	int ret;

	ret = fts1ba90a_reset(ts);
	if (ret)
		return ret;

	/* A reset returns the sponge to its defaults. */
	ts->sponge_mode = 0;

	return fts1ba90a_sense_on(ts);
}

static int fts1ba90a_power_on(struct fts1ba90a *ts)
{
	int ret;

	ret = regulator_enable(ts->vddio);
	if (ret)
		return ret;

	/* downstream raises the IO rail 1 ms ahead of the analog rail */
	usleep_range(1000, 2000);

	ret = regulator_enable(ts->avdd);
	if (ret) {
		regulator_disable(ts->vddio);
		return ret;
	}

	usleep_range(10000, 11000);

	return 0;
}

static void fts1ba90a_power_off(void *data)
{
	struct fts1ba90a *ts = data;

	regulator_disable(ts->avdd);
	usleep_range(4000, 5000);
	regulator_disable(ts->vddio);
}

/*
 * Ask the controller to change power mode and read the mode back. The mode
 * register latches a few milliseconds after the write, so poll it; a firmware
 * that does not echo the value is not fatal, it only means the wake gesture is
 * unproven for this suspend.
 */
static int fts1ba90a_set_opmode(struct fts1ba90a *ts, u8 mode)
{
	u8 cmd[2] = { FTS_SET_GET_OPMODE, mode };
	u8 readback = 0xff;
	int ret, retry;

	for (retry = 0; retry < 3; retry++) {
		ret = fts1ba90a_write(ts, cmd, sizeof(cmd));
		if (ret)
			return ret;

		msleep(5);

		ret = fts1ba90a_read(ts, cmd, 1, &readback, 1);
		if (!ret && readback == mode)
			return 0;
	}

	dev_warn(&ts->client->dev,
		 "power mode read-back mismatch: wrote %#x, read %#x\n",
		 mode, readback);

	return -EAGAIN;
}

/*
 * Tell the firmware which low-power gestures it should watch for. The block is
 * written and then committed with a notify command; a firmware without the
 * gesture library simply ignores both.
 */
static int fts1ba90a_write_sponge(struct fts1ba90a *ts, u16 offset,
				  const u8 *data, size_t len)
{
	u8 cmd[3 + FTS_SPONGE_DATA_MAX];
	int ret;

	if (!len || len > FTS_SPONGE_DATA_MAX)
		return -EINVAL;

	cmd[0] = FTS_SPONGE_READ_WRITE;
	cmd[1] = (offset >> 8) & 0xff;
	cmd[2] = offset & 0xff;
	memcpy(&cmd[3], data, len);

	ret = fts1ba90a_write(ts, cmd, 3 + len);
	if (ret)
		return ret;

	cmd[0] = FTS_SPONGE_NOTIFY;

	return fts1ba90a_write(ts, cmd, 3);
}

/*
 * The mode byte is shared by double tap to wake and FOD, so update it from
 * the cached value instead of overwriting the other feature's bit.
 */
static int fts1ba90a_update_sponge_mode_locked(struct fts1ba90a *ts,
					       u8 set, u8 clear)
{
	u8 mode = (ts->sponge_mode & ~clear) | set;
	int ret;

	lockdep_assert_held(&ts->fod_lock);

	ret = fts1ba90a_write_sponge(ts, FTS_SPONGE_OFFSET_MODE, &mode, 1);
	if (!ret)
		ts->sponge_mode = mode;

	return ret;
}

static int fts1ba90a_update_sponge_mode(struct fts1ba90a *ts, u8 set, u8 clear)
{
	int ret;

	mutex_lock(&ts->fod_lock);
	ret = fts1ba90a_update_sponge_mode_locked(ts, set, clear);
	mutex_unlock(&ts->fod_lock);

	return ret;
}

static int fts1ba90a_write_fod_rect_locked(struct fts1ba90a *ts,
					   const u16 rect[4])
{
	u8 data[8];
	int i;

	for (i = 0; i < 4; i++)
		put_unaligned_le16(rect[i], &data[i * 2]);

	return fts1ba90a_write_sponge(ts, FTS_SPONGE_OFFSET_FOD_RECT,
				      data, sizeof(data));
}

static int fts1ba90a_set_fod_mode_locked(struct fts1ba90a *ts, bool enable)
{
	int ret;

	lockdep_assert_held(&ts->fod_lock);

	if (!enable)
		return fts1ba90a_update_sponge_mode_locked(ts, 0,
							   FTS_MODE_PRESS);

	if (!ts->fod_rect_valid)
		return -EINVAL;

	ret = fts1ba90a_write_fod_rect_locked(ts, ts->fod_rect);
	if (ret)
		return ret;

	ret = fts1ba90a_update_sponge_mode_locked(ts, FTS_MODE_PRESS, 0);
	if (ret)
		return ret;

	/* Samsung enables sponge press before publishing the press policy. */
	return fts1ba90a_write_sponge(ts, FTS_SPONGE_OFFSET_PRESS_PROPERTY,
				      &ts->fod_property, 1);
}

/* Callers hold fod_lock and must sysfs_notify("fod_state") after unlock. */
static void fts1ba90a_fod_publish_locked(struct fts1ba90a *ts,
					 enum fts1ba90a_fod_state state,
					 u16 x, u16 y)
{
	ts->fod_state = state;
	ts->fod_x = x;
	ts->fod_y = y;
	ts->fod_sequence++;
}

static void fts1ba90a_fod_notify(struct fts1ba90a *ts)
{
	sysfs_notify(&ts->client->dev.kobj, NULL, "fod_state");
}

/*
 * Arm double tap to wake: keep the rails up, enter low-power mode and enable
 * the double-tap gesture. Two one-byte writes do the arming (0x31 = 1, then
 * 0x39 = 2); the rails stay powered, so this is deliberately not power_off().
 */
static int fts1ba90a_arm_gesture(struct fts1ba90a *ts)
{
	u8 cmd[2] = { FTS_WRITE_WAKEUP_GESTURE, FTS_WAKEUP_GESTURE_DOUBLETAP };
	int ret;

	ret = fts1ba90a_update_sponge_mode(ts, FTS_MODE_DOUBLETAP_WAKEUP, 0);
	if (ret)
		dev_warn(&ts->client->dev,
			 "failed to set the gesture mode: %d\n", ret);

	ret = fts1ba90a_set_opmode(ts, FTS_OPMODE_LOWPOWER);
	if (ret && ret != -EAGAIN)
		return ret;
	if (ret)
		dev_warn(&ts->client->dev,
			 "low-power mode not confirmed, arming anyway\n");

	return fts1ba90a_write(ts, cmd, sizeof(cmd));
}

/*
 * Undo the arming on the way out of a low-power suspend. Returns whether the
 * controller confirmed that it is scanning normally again.
 */
static int fts1ba90a_disarm_gesture(struct fts1ba90a *ts)
{
	u8 cmd[2] = { FTS_WRITE_WAKEUP_GESTURE, 0x00 };
	int ret;

	ret = fts1ba90a_write(ts, cmd, sizeof(cmd));
	if (ret)
		dev_warn(&ts->client->dev,
			 "failed to clear the wake gesture: %d\n", ret);

	ret = fts1ba90a_update_sponge_mode(ts, 0, FTS_MODE_DOUBLETAP_WAKEUP);
	if (ret)
		dev_warn(&ts->client->dev,
			 "failed to clear the gesture mode: %d\n", ret);

	return fts1ba90a_set_opmode(ts, FTS_OPMODE_NORMAL);
}

/*
 * Low-power frames are gesture events: eid 2, the Samsung gesture feature, the
 * double-tap type and finally the wake gesture id. Only that last combination
 * means "the user double tapped".
 */
static bool fts1ba90a_is_double_tap(const u8 *ev)
{
	return (ev[0] & 0x3) == FTS_EV_GESTURE &&
	       ((ev[0] >> 6) & 0x3) == FTS_GESTURE_SAMSUNG_FEATURE &&
	       ((ev[0] >> 2) & 0xf) == FTS_SPONGE_EVENT_DOUBLETAP &&
	       ev[1] == FTS_GESTURE_ID_DOUBLETAP_WAKEUP;
}

/*
 * An FOD gesture frame: eid 2, the Samsung gesture feature and the sponge
 * PRESS type; byte 1 is the FOD event and bytes 2-4 carry the 12-bit raw
 * coordinates in the same packing as a coordinate event. Returns whether the
 * frame was an FOD frame (consumed, even while FOD is disabled).
 */
static bool fts1ba90a_report_fod_gesture(struct fts1ba90a *ts, const u8 *ev)
{
	enum fts1ba90a_fod_state state;
	bool notify = false;

	if ((ev[0] & 0x3) != FTS_EV_GESTURE ||
	    ((ev[0] >> 6) & 0x3) != FTS_GESTURE_SAMSUNG_FEATURE ||
	    ((ev[0] >> 2) & 0xf) != FTS_SPONGE_EVENT_PRESS)
		return false;

	switch (ev[1]) {
	case FTS_FOD_EVENT_PRESS:
		state = FTS_FOD_PRESSED;
		break;
	case FTS_FOD_EVENT_RELEASE:
		state = FTS_FOD_RELEASED;
		break;
	case FTS_FOD_EVENT_OUT:
		state = FTS_FOD_OUT;
		break;
	case FTS_FOD_EVENT_VI:
		state = FTS_FOD_VI;
		break;
	default:
		return true;
	}

	mutex_lock(&ts->fod_lock);
	if (ts->fod_enabled) {
		fts1ba90a_fod_publish_locked(ts, state,
					     ev[2] << 4 | ev[4] >> 4,
					     ev[3] << 4 | (ev[4] & 0xf));
		notify = true;
	}
	mutex_unlock(&ts->fod_lock);

	if (notify)
		fts1ba90a_fod_notify(ts);

	return true;
}

/*
 * Keep finger contacts that start inside the FOD rectangle away from the
 * desktop while FOD is enabled. A slot is classified when it starts: begun
 * inside, it belongs to the reader until its physical RELEASE (even if FOD is
 * disabled meanwhile, so a held finger never turns into a new desktop touch);
 * begun outside, it keeps working across the rectangle. The first in-rectangle
 * PRESS is also published, for firmware that omits the FOD PRESS gesture.
 */
static bool fts1ba90a_fod_filter_touch(struct fts1ba90a *ts, unsigned int slot,
				       unsigned int action, u16 x, u16 y)
{
	bool suppress;
	bool notify = false;

	mutex_lock(&ts->fod_lock);
	if (action == FTS_ACTION_RELEASE) {
		suppress = test_and_clear_bit(slot, &ts->fod_suppressed_slots);
		if (suppress && ts->fod_enabled) {
			fts1ba90a_fod_publish_locked(ts, FTS_FOD_RELEASED, x, y);
			notify = true;
		}
		goto out;
	}

	/* A fresh PRESS starts a new contact if firmware missed the RELEASE. */
	if (action == FTS_ACTION_PRESS)
		clear_bit(slot, &ts->fod_suppressed_slots);

	if (ts->fod_enabled && ts->fod_rect_valid &&
	    action == FTS_ACTION_PRESS &&
	    x >= ts->fod_rect[0] && x <= ts->fod_rect[2] &&
	    y >= ts->fod_rect[1] && y <= ts->fod_rect[3]) {
		set_bit(slot, &ts->fod_suppressed_slots);
		fts1ba90a_fod_publish_locked(ts, FTS_FOD_PRESSED, x, y);
		notify = true;
	}

	suppress = test_bit(slot, &ts->fod_suppressed_slots);
out:
	mutex_unlock(&ts->fod_lock);

	if (notify)
		fts1ba90a_fod_notify(ts);

	return suppress;
}

static void fts1ba90a_report_touch(struct fts1ba90a *ts, const u8 *ev)
{
	unsigned int slot, action, ttype, x, y, z;

	if ((ev[0] & 0x3) != FTS_EV_COORDINATE)
		return;

	slot = (ev[0] >> 2) & 0xf;
	if (slot >= FTS_MAX_FINGERS)
		return;

	action = ev[0] >> 6;
	x = (ev[1] << 4) | (ev[3] >> 4);
	y = (ev[2] << 4) | (ev[3] & 0xf);

	if (fts1ba90a_fod_filter_touch(ts, slot, action, x, y))
		return;

	ttype = ((ev[6] >> 6) << 2) | (ev[7] >> 6);
	switch (ttype) {
	case FTS_TTYPE_NORMAL:
	case FTS_TTYPE_GLOVE:
	case FTS_TTYPE_WET:
		break;
	case FTS_TTYPE_PALM:
		/*
		 * The controller classifies large contacts as palms; let them
		 * drop rather than report a phantom finger (palm rejection).
		 */
		input_mt_slot(ts->input, slot);
		input_mt_report_slot_inactive(ts->input);
		return;
	default:
		return;
	}

	input_mt_slot(ts->input, slot);

	if (action == FTS_ACTION_RELEASE) {
		input_mt_report_slot_inactive(ts->input);
		return;
	}

	if (action != FTS_ACTION_PRESS && action != FTS_ACTION_MOVE)
		return;

	z = ev[6] & 0x3f;

	input_mt_report_slot_state(ts->input, MT_TOOL_FINGER, true);
	touchscreen_report_pos(ts->input, &ts->prop, x, y, true);
	input_report_abs(ts->input, ABS_MT_TOUCH_MAJOR, ev[4]);
	input_report_abs(ts->input, ABS_MT_TOUCH_MINOR, ev[5]);
	input_report_abs(ts->input, ABS_MT_PRESSURE, z ? z : 1);
}

/*
 * While the S Pen is within range of the digitizer, reject finger contacts
 * (palm rejection): release every slot still active and drop this frame.
 */
static void fts1ba90a_suppress_touch(struct fts1ba90a *ts)
{
	int i;

	for (i = 0; i < FTS_MAX_FINGERS; i++) {
		input_mt_slot(ts->input, i);
		input_mt_report_slot_inactive(ts->input);
	}
	input_mt_sync_frame(ts->input);
	input_sync(ts->input);
}

static void fts1ba90a_report_wake(struct fts1ba90a *ts)
{
	input_report_key(ts->input, KEY_WAKEUP, 1);
	input_sync(ts->input);
	input_report_key(ts->input, KEY_WAKEUP, 0);
	input_sync(ts->input);

	/*
	 * The frame is only read once the system is running again, so the key by
	 * itself does not hold it awake. Account the wake and keep it from
	 * re-suspending before userspace has seen the key.
	 */
	pm_wakeup_event(&ts->client->dev, 200);

	dev_info(&ts->client->dev, "double tap to wake\n");
}

static irqreturn_t fts1ba90a_irq_handler(int irq, void *dev_id)
{
	struct fts1ba90a *ts = dev_id;
	u8 cmd = FTS_READ_ONE_EVENT;
	int count, i, ret;

	ret = fts1ba90a_read(ts, &cmd, 1, ts->events, FTS_EVENT_SIZE);
	if (ret)
		return IRQ_HANDLED;

	/* remaining FIFO depth rides in byte 7 of every event */
	count = (ts->events[7] & 0x3f) + 1;
	if (count > FTS_FIFO_MAX)
		count = FTS_FIFO_MAX;

	if (count > 1) {
		cmd = FTS_READ_ALL_EVENT;
		ret = fts1ba90a_read(ts, &cmd, 1,
				     ts->events + FTS_EVENT_SIZE,
				     (count - 1) * FTS_EVENT_SIZE);
		if (ret)
			count = 1;
	}

	for (i = 0; i < count; i++) {
		const u8 *ev = ts->events + i * FTS_EVENT_SIZE;

		if (fts1ba90a_report_fod_gesture(ts, ev))
			continue;

		if (fts1ba90a_is_double_tap(ev)) {
			fts1ba90a_report_wake(ts);
			continue;
		}

		if (wacom_wez01_should_suppress_touch()) {
			fts1ba90a_suppress_touch(ts);
			break;
		}
		fts1ba90a_report_touch(ts, ev);
	}

	if (!wacom_wez01_should_suppress_touch()) {
		input_mt_sync_frame(ts->input);
		input_sync(ts->input);
	}

	return IRQ_HANDLED;
}

static void fts1ba90a_report_version(struct fts1ba90a *ts)
{
	u8 cmd = FTS_READ_DEVICE_ID;
	u8 id[5];
	u8 fw[9];
	int ret;

	ret = fts1ba90a_read(ts, &cmd, 1, id, sizeof(id));
	if (ret)
		return;

	if (id[2] != FTS_CHIP_ID0 || id[3] != FTS_CHIP_ID1)
		dev_warn(&ts->client->dev, "unexpected chip id: %*ph\n",
			 (int)sizeof(id), id);

	cmd = FTS_READ_FW_VERSION;
	ret = fts1ba90a_read(ts, &cmd, 1, fw, sizeof(fw));
	if (ret)
		return;

	dev_info(&ts->client->dev,
		 "fw version 0x%04x, config 0x%04x, main 0x%04x\n",
		 get_unaligned_be16(&fw[0]), get_unaligned_be16(&fw[2]),
		 get_unaligned_le16(&fw[4]));
}

/*
 * The user-facing switch. There is no upstream Linux control for this and no
 * standard device-tree property, so the port exposes its own attribute; the
 * feature stays off until something enables it because the controller keeps
 * scanning with both rails powered for the whole suspend.
 */
static ssize_t double_tap_to_wake_show(struct device *dev,
				       struct device_attribute *attr, char *buf)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);

	return sysfs_emit(buf, "%d\n", ts->dtw_enabled);
}

static ssize_t double_tap_to_wake_store(struct device *dev,
					struct device_attribute *attr,
					const char *buf, size_t count)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	bool enabled;
	int ret;

	ret = kstrtobool(buf, &enabled);
	if (ret)
		return ret;

	ts->dtw_enabled = enabled;
	dev_info(dev, "double tap to wake %s\n",
		 enabled ? "enabled" : "disabled");

	return count;
}
static DEVICE_ATTR_RW(double_tap_to_wake);

/*
 * FOD bridge for a userspace UDFPS backend, the same contract as the SM-X910
 * Goodix bridge: fod_rect and fod_property are staged and applied when
 * fod_enable is set; fod_state reads "<state> <x> <y> <sequence>" and is
 * sysfs_notify()-ed on every change.
 */
static ssize_t fod_enable_show(struct device *dev,
			       struct device_attribute *attr, char *buf)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	bool enabled;

	mutex_lock(&ts->fod_lock);
	enabled = ts->fod_enabled;
	mutex_unlock(&ts->fod_lock);

	return sysfs_emit(buf, "%u\n", enabled);
}

static ssize_t fod_enable_store(struct device *dev,
				struct device_attribute *attr,
				const char *buf, size_t count)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	bool enable;
	int ret;

	ret = kstrtobool(buf, &enable);
	if (ret)
		return ret;

	mutex_lock(&ts->fod_lock);
	if (enable == ts->fod_enabled) {
		ret = 0;
		goto out;
	}

	ret = fts1ba90a_set_fod_mode_locked(ts, enable);
	if (!ret) {
		ts->fod_enabled = enable;
		/* Suppressed slots are kept until their physical RELEASE. */
		if (!enable)
			fts1ba90a_fod_publish_locked(ts, FTS_FOD_IDLE, 0, 0);
	}
out:
	mutex_unlock(&ts->fod_lock);
	if (ret)
		return ret;
	if (!enable)
		fts1ba90a_fod_notify(ts);

	return count;
}
static DEVICE_ATTR_ADMIN_RW(fod_enable);

static ssize_t fod_rect_show(struct device *dev,
			     struct device_attribute *attr, char *buf)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	ssize_t count;

	mutex_lock(&ts->fod_lock);
	count = sysfs_emit(buf, "%u %u %u %u\n", ts->fod_rect[0],
			   ts->fod_rect[1], ts->fod_rect[2], ts->fod_rect[3]);
	mutex_unlock(&ts->fod_lock);

	return count;
}

static ssize_t fod_rect_store(struct device *dev,
			      struct device_attribute *attr,
			      const char *buf, size_t count)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	unsigned int value[4];
	u16 rect[4];
	int ret = 0;

	if (sscanf(buf, "%u %u %u %u", &value[0], &value[1],
		   &value[2], &value[3]) != 4)
		return -EINVAL;
	if (value[0] >= value[2] || value[1] >= value[3] ||
	    value[2] > FTS_MAX_X || value[3] > FTS_MAX_Y)
		return -ERANGE;

	rect[0] = value[0];
	rect[1] = value[1];
	rect[2] = value[2];
	rect[3] = value[3];

	mutex_lock(&ts->fod_lock);
	if (ts->fod_enabled)
		ret = fts1ba90a_write_fod_rect_locked(ts, rect);
	if (!ret) {
		memcpy(ts->fod_rect, rect, sizeof(rect));
		ts->fod_rect_valid = true;
	}
	mutex_unlock(&ts->fod_lock);

	return ret ? ret : count;
}
static DEVICE_ATTR_ADMIN_RW(fod_rect);

static ssize_t fod_property_show(struct device *dev,
				 struct device_attribute *attr, char *buf)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	u8 property;

	mutex_lock(&ts->fod_lock);
	property = ts->fod_property;
	mutex_unlock(&ts->fod_lock);

	return sysfs_emit(buf, "%u\n", property);
}

static ssize_t fod_property_store(struct device *dev,
				  struct device_attribute *attr,
				  const char *buf, size_t count)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	unsigned int property;
	int ret;

	ret = kstrtouint(buf, 0, &property);
	if (ret)
		return ret;
	if (property > 3)
		return -ERANGE;

	mutex_lock(&ts->fod_lock);
	if (ts->fod_enabled) {
		u8 value = property;

		ret = fts1ba90a_write_sponge(ts,
					     FTS_SPONGE_OFFSET_PRESS_PROPERTY,
					     &value, 1);
	}
	if (!ret)
		ts->fod_property = property;
	mutex_unlock(&ts->fod_lock);

	return ret ? ret : count;
}
static DEVICE_ATTR_ADMIN_RW(fod_property);

static ssize_t fod_state_show(struct device *dev,
			      struct device_attribute *attr, char *buf)
{
	static const char *const names[] = {
		[FTS_FOD_IDLE] = "idle",
		[FTS_FOD_PRESSED] = "pressed",
		[FTS_FOD_RELEASED] = "released",
		[FTS_FOD_OUT] = "out",
		[FTS_FOD_VI] = "vi",
	};
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	ssize_t count;

	mutex_lock(&ts->fod_lock);
	count = sysfs_emit(buf, "%s %u %u %llu\n", names[ts->fod_state],
			   ts->fod_x, ts->fod_y,
			   (unsigned long long)ts->fod_sequence);
	mutex_unlock(&ts->fod_lock);

	return count;
}
static DEVICE_ATTR_RO(fod_state);

/*
 * An authentication client may not survive suspend. Disable sponge PRESS
 * while the controller is still powered, drop all FOD state and wake pollers;
 * userspace must re-arm after resume.
 */
static void fts1ba90a_fod_close(struct fts1ba90a *ts)
{
	bool notify = false;
	int ret = 0;

	mutex_lock(&ts->fod_lock);
	if (ts->fod_enabled) {
		ret = fts1ba90a_set_fod_mode_locked(ts, false);
		ts->fod_enabled = false;
		fts1ba90a_fod_publish_locked(ts, FTS_FOD_IDLE, 0, 0);
		notify = true;
	}
	ts->fod_suppressed_slots = 0;
	mutex_unlock(&ts->fod_lock);

	if (ret)
		dev_warn(&ts->client->dev,
			 "failed to disable FOD at suspend: %d\n", ret);
	if (notify)
		fts1ba90a_fod_notify(ts);
}

static struct attribute *fts1ba90a_attrs[] = {
	&dev_attr_double_tap_to_wake.attr,
	&dev_attr_fod_enable.attr,
	&dev_attr_fod_rect.attr,
	&dev_attr_fod_property.attr,
	&dev_attr_fod_state.attr,
	NULL,
};

static const struct attribute_group fts1ba90a_attr_group = {
	.attrs = fts1ba90a_attrs,
};

static int fts1ba90a_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct fts1ba90a *ts;
	struct input_dev *input;
	int ret;

	if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C))
		return -ENODEV;

	if (!client->irq)
		return dev_err_probe(dev, -EINVAL, "no irq specified\n");

	ts = devm_kzalloc(dev, sizeof(*ts), GFP_KERNEL);
	if (!ts)
		return -ENOMEM;

	ts->client = client;
	i2c_set_clientdata(client, ts);

	ret = devm_mutex_init(dev, &ts->fod_lock);
	if (ret)
		return ret;
	/* Samsung's default press policy, as on the SM-X910 bridge. */
	ts->fod_property = 3;

	ts->avdd = devm_regulator_get(dev, "avdd");
	if (IS_ERR(ts->avdd))
		return dev_err_probe(dev, PTR_ERR(ts->avdd),
				     "failed to get avdd\n");

	ts->vddio = devm_regulator_get(dev, "vddio");
	if (IS_ERR(ts->vddio))
		return dev_err_probe(dev, PTR_ERR(ts->vddio),
				     "failed to get vddio\n");

	input = devm_input_allocate_device(dev);
	if (!input)
		return -ENOMEM;

	ts->input = input;
	input->name = "FTS1BA90A Touchscreen";
	input->id.bustype = BUS_I2C;

	/* libinput ignores keys the device never declared. */
	input_set_capability(input, EV_KEY, KEY_WAKEUP);

	input_set_abs_params(input, ABS_MT_POSITION_X, 0, FTS_MAX_X, 0, 0);
	input_set_abs_params(input, ABS_MT_POSITION_Y, 0, FTS_MAX_Y, 0, 0);
	input_set_abs_params(input, ABS_MT_TOUCH_MAJOR, 0, 255, 0, 0);
	input_set_abs_params(input, ABS_MT_TOUCH_MINOR, 0, 255, 0, 0);
	input_set_abs_params(input, ABS_MT_PRESSURE, 0, FTS_MAX_PRESSURE, 0, 0);

	touchscreen_parse_properties(input, true, &ts->prop);

	ret = input_mt_init_slots(input, FTS_MAX_FINGERS,
				  INPUT_MT_DIRECT | INPUT_MT_DROP_UNUSED);
	if (ret)
		return ret;

	ret = fts1ba90a_power_on(ts);
	if (ret)
		return dev_err_probe(dev, ret, "failed to power on\n");

	ret = devm_add_action_or_reset(dev, fts1ba90a_power_off, ts);
	if (ret)
		return ret;

	ret = fts1ba90a_start(ts);
	if (ret)
		return dev_err_probe(dev, ret, "failed to initialize\n");

	fts1ba90a_report_version(ts);

	ret = devm_request_threaded_irq(dev, client->irq, NULL,
					fts1ba90a_irq_handler, IRQF_ONESHOT,
					client->name, ts);
	if (ret)
		return dev_err_probe(dev, ret, "failed to request irq\n");

	ret = input_register_device(input);
	if (ret)
		return dev_err_probe(dev, ret, "failed to register input\n");

	/*
	 * Register as a wake source: the low-power gesture can then be armed for
	 * a suspend, and device_may_wakeup() gates it.
	 */
	device_init_wakeup(dev, true);

	ret = devm_device_add_group(dev, &fts1ba90a_attr_group);
	if (ret)
		return dev_err_probe(dev, ret, "failed to create sysfs attributes\n");

	return 0;
}

static int fts1ba90a_suspend(struct device *dev)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	int ret;

	fts1ba90a_fod_close(ts);

	if (!ts->dtw_enabled || !device_may_wakeup(dev))
		goto power_off;

	ret = enable_irq_wake(ts->client->irq);
	if (ret) {
		dev_warn(dev, "irq %d cannot wake the system: %d\n",
			 ts->client->irq, ret);
		goto power_off;
	}

	/* Release anything still down before the controller stops reporting. */
	fts1ba90a_suppress_touch(ts);

	ret = fts1ba90a_arm_gesture(ts);
	if (ret) {
		dev_warn(dev, "failed to arm double tap to wake: %d\n", ret);
		disable_irq_wake(ts->client->irq);
		goto power_off;
	}

	ts->lpm_suspended = true;

	return 0;

power_off:
	disable_irq(ts->client->irq);
	fts1ba90a_power_off(ts);

	return 0;
}

static int fts1ba90a_resume(struct device *dev)
{
	struct fts1ba90a *ts = dev_get_drvdata(dev);
	int ret;

	if (ts->lpm_suspended) {
		ts->lpm_suspended = false;

		disable_irq_wake(ts->client->irq);

		ret = fts1ba90a_disarm_gesture(ts);
		if (ret) {
			/*
			 * The controller did not confirm that it left low-power
			 * mode; re-initialise rather than leave the tablet with no
			 * touch input.
			 */
			dev_warn(dev,
				 "low-power mode not cleared (%d), re-initialising\n",
				 ret);
			ret = fts1ba90a_start(ts);
			if (ret)
				dev_err(dev, "failed to re-initialise: %d\n", ret);
		}

		return 0;
	}

	ret = fts1ba90a_power_on(ts);
	if (ret)
		return ret;

	ret = fts1ba90a_start(ts);
	if (ret)
		return ret;

	enable_irq(ts->client->irq);

	return 0;
}

static DEFINE_SIMPLE_DEV_PM_OPS(fts1ba90a_pm_ops,
				fts1ba90a_suspend, fts1ba90a_resume);

static const struct of_device_id fts1ba90a_of_match[] = {
	{ .compatible = "st,fts1ba90a" },
	{ }
};
MODULE_DEVICE_TABLE(of, fts1ba90a_of_match);

static const struct i2c_device_id fts1ba90a_id[] = {
	{ "fts1ba90a" },
	{ }
};
MODULE_DEVICE_TABLE(i2c, fts1ba90a_id);

static struct i2c_driver fts1ba90a_driver = {
	.driver = {
		.name = "fts1ba90a",
		.of_match_table = fts1ba90a_of_match,
		.pm = pm_sleep_ptr(&fts1ba90a_pm_ops),
		.probe_type = PROBE_PREFER_ASYNCHRONOUS,
	},
	.probe = fts1ba90a_probe,
	.id_table = fts1ba90a_id,
};
module_i2c_driver(fts1ba90a_driver);

MODULE_DESCRIPTION("STMicroelectronics FTS1BA90A touchscreen driver");
MODULE_LICENSE("GPL");

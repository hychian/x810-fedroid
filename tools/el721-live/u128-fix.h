/* Host-tool shim: Fedora kernel-headers 7.3 uapi asm/ptrace.h and
 * asm/sigcontext.h use __u128, which linux 7.2's tools/include types.h
 * copies do not define. Only affects host programs built for the build. */
#ifndef KBUILD_LOCAL_U128_FIX
#define KBUILD_LOCAL_U128_FIX
#ifdef __SIZEOF_INT128__
typedef unsigned __int128 __u128 __attribute__((aligned(16)));
typedef __int128 __s128 __attribute__((aligned(16)));
#endif
#endif

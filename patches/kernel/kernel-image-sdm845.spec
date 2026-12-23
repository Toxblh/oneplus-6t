Name: kernel-image-qualcomm-sdm845
Release: alt1.rc1.op6t2
%define kernel_src_version	7.0
%define kernel_base_version	7.1
%define kernel_sublevel	.0
%define kernel_extra_version	%nil
%define kversion	%kernel_base_version%kernel_sublevel%kernel_extra_version
%define kernel_latest	mainline
Version: %kversion

%define krelease	%release

%define flavour		%( s='%name'; printf %%s "${s#kernel-image-}" )
%define base_flavour	%( s='%flavour'; printf %%s "${s%%%%-*}" )
%define sub_flavour	%( s='%flavour'; expr + "$s" : '[[:digit:]]\\+\\.[[:digit:]]\\+$' >/dev/null && s=def; printf %%s "${s#*-}" )

# Build options
# You can change compiler version by editing this line:
%define kgcc_version	%__gcc_version_base

#Remove oss
%def_disable oss
## Don't edit below this line ##################################

%define modules_dir	/lib/modules/%kversion-%flavour-%krelease
%define kheaders_dir	%_prefix/include/linux-%kversion-%flavour
%define kbuild_dir	%_prefix/src/linux-%kversion-%flavour-%krelease
%define old_kbuild_dir	%_prefix/src/linux-%kversion-%flavour

%brp_strip_none /boot/*
%add_verify_elf_skiplist %modules_dir/*

Summary: The Linux kernel (the core of the Linux operating system)
License: GPL-2.0-only
Group: System/Kernel and hardware
Url: http://www.kernel.org/

Patch0: %name-7.1.0-alt1.rc1.patch
# OnePlus 6T (fajita): cameras, CVD 2.3 voice, QSEECOM TEE + Goodix fingerprint
Patch101: 0001-media-i2c-imx371-add-2x2-binned-2304x1728-mode-fix-pixel-rate.patch
Patch102: 0002-media-i2c-imx376-report-VT-pixel-rate-allow-16x-analogue-gain.patch
Patch103: 0003-media-i2c-imx519-report-VT-pixel-rate-for-C-PHY.patch
Patch104: 0004-arm64-dts-qcom-sdm845-oneplus-talk-CVD-2.3-to-the-vo.patch
Patch105: 0005-firmware-qcom-scm-do-not-WARN-on-an-unsupported-qsee.patch
Patch106: 0006-firmware-qcom-scm-add-QSEECom-app-loading-and-listen.patch
Patch107: 0007-tee-add-Qualcomm-QSEECOM-TEE-driver.patch
Patch108: 0008-firmware-qcom-scm-add-QSEECom-app-shutdown.patch
Patch109: 0009-tee-qseecom-unload-an-application-when-its-load-sess.patch
Patch110: 0010-tee-qseecom-reject-a-request-too-short-for-the-addre.patch
Patch111: 0011-Documentation-tee-document-the-QSEECOM-driver.patch
Patch112: 0012-tee-qseecom-replace-a-stale-registry-entry-instead-o.patch
Patch113: 0013-tee-qseecom-require-CAP_SYS_ADMIN-to-open-the-privil.patch
Patch114: 0014-firmware-qcom-scm-verify-the-image-really-is-TZ-memo.patch
Patch115: 0015-firmware-qcom-scm-do-not-truncate-the-listener-id.patch
Patch116: 0016-tee-qseecom-drop-the-references-the-core-took-before.patch
Patch117: 0017-tee-qseecom-only-free-a-listener-once-TZ-has-let-go-.patch
Patch118: 0018-tee-qseecom-refuse-an-invoke-that-cannot-be-staged-r.patch
Patch119: 0019-tee-qseecom-unregister-the-device-whose-registration.patch
Patch120: 0020-tee-qseecom-say-why-qcom_mdt_load-is-not-the-missing.patch
Patch121: 0021-Documentation-tee-say-what-the-copy-through-guarante.patch
Patch122: 0022-tee-qseecom-describe-the-two-struct-members-kernel-d.patch
Patch123: 0023-tee-qseecom-record-that-the-image-layout-was-tested-.patch
Patch124: 0024-tee-qseecom-unload-an-application-that-could-not-be-.patch
Patch125: 0025-tee-qseecom-do-not-let-a-session-outlive-the-applica.patch
Patch126: 0026-tee-qseecom-use-the-facilities-the-kernel-already-ha.patch
Patch127: 0027-tee-qseecom-do-not-sleep-inside-the-supplicant-s-wai.patch
Patch128: 0028-tee-qseecom-allow-only-one-supplicant-at-a-time.patch
Patch129: 0029-tee-qseecom-refuse-an-answer-to-a-request-that-has-m.patch
Patch130: 0030-firmware-qcom-scm-answer-a-listener-before-abandonin.patch
Patch131: 0031-tee-qseecom-allocate-through-the-core-s-dynamic-shm-.patch
Patch132: 0032-Documentation-tee-the-supplicant-s-blast-radius-and-.patch
Patch133: 0033-MAINTAINERS-add-the-Qualcomm-QSEECOM-TEE-driver.patch
Patch134: 0034-soc-qcom-mdt_loader-assemble-an-image-as-one-contigu.patch
Patch135: 0035-tee-qseecom-load-the-image-from-firmware-not-from-us.patch
Patch136: 0036-tee-qseecom-drop-every-parameter-s-reference-before-.patch
Patch137: 0037-tee-qseecom-allow-one-receiver-not-one-opener-on-the.patch
Patch138: 0038-tee-qseecom-bind-a-supplicant-s-answer-to-the-reques.patch
Patch139: 0039-tee-qseecom-keep-at-most-one-registry-entry-per-appl.patch
Patch140: 0040-firmware-qcom-scm-report-the-qseecom-paths-that-leav.patch
Patch141: 0041-Documentation-tee-what-qseecom-does-not-report-back.patch
Patch142: 0042-tee-qseecom-reference-count-applications-instead-of-.patch
Patch143: 0043-tee-qseecom-say-why-this-driver-exists-alongside-QTE.patch
Patch144: 0044-tee-qseecom-restate-why-this-driver-exists-as-a-case.patch
Patch145: 0045-Documentation-fixes.patch
Patch146: 0046-firmware-qcom-scm-sort-qseecom-declarations-in-rever.patch
Patch147: 0047-firmware-qcom-scm-keep-TZ-memory-below-4-GiB-for-QSE.patch
Patch148: 0048-firmware-qcom-scm-accept-single-file-images-in-qseec.patch
Patch149: 0049-tee-qseecom-load-single-file-application-images.patch
Patch150: 0050-dt-bindings-input-add-Goodix-fingerprint-sensor.patch
Patch151: 0051-input-misc-add-Goodix-SPI-fingerprint-sensor-driver.patch
Patch152: 0052-Documentation-input-document-the-Goodix-SPI-fingerpr.patch
Patch153: 0053-tee-qseecom-let-the-freezer-through-a-wait-on-the-su.patch
Patch154: 0054-input-misc-goodix_fp_spi-report-the-in-display-senso.patch
Patch155: 0055-Input-rmi4-i2c-keep-power-over-suspend-for-a-wakeup-.patch
Patch156: 0056-arm64-dts-qcom-sdm845-oneplus-fajita-add-the-Goodix-.patch
Patch157: 0057-arm64-configs-sdm845-enable-TEE_QSEECOM-and-INPUT_GO.patch
Patch158: 0058-nfc-nxp-nci-report-MIFARE-Classic-targets-and-enable.patch
Patch159: 0059-nfc-nxp-nci-fix-self-deadlock-in-nxp_nci_remove.patch
Patch160: 0060-Input-goodix_fp_spi-do-not-arm-the-finger-IRQ-for-wa.patch
Patch161: 0061-nfc-nci-nxp-tag-cmd.patch
Patch162: 0062-nfc-nci-ndef-type4-listen.patch

ExclusiveArch: aarch64

%define make_target Image

%define image_path arch/%base_arch/boot/%make_target

%define arch_dir %base_arch

%define kvm_modules_dir arch/%arch_dir/kvm

# On some architectures (at least ppc64le) kernel image is ELF and
# eu-findtextrel will fail if it is not a DSO or PIE.
%add_verify_elf_skiplist /boot/vmlinuz-*

%define _unpackaged_files_terminate_build 1

ExclusiveOS: Linux

Requires(pre,postun): bootloader-utils
Requires(pre,postun): kmod
Requires(pre,postun): mkinitrd

BuildRequires(pre): rpm-build-kernel
BuildRequires: banner
BuildRequires: bc
BuildRequires: dwarves >= 1.16
BuildRequires: flex
BuildRequires: gcc%kgcc_version
BuildRequires: gcc%kgcc_version-c++
BuildRequires: gcc%kgcc_version-plugin-devel
BuildRequires: kernel-source-%kernel_src_version
BuildRequires: kmod
BuildRequires: libdb4-devel
BuildRequires: libelf-devel
BuildRequires: libgmp-devel
BuildRequires: libmpc-devel
BuildRequires: libzstd-devel
BuildRequires: lzma-utils
BuildRequires: openssl
BuildRequires: openssl-devel
BuildRequires: rsync
BuildRequires: zlib-devel
BuildRequires: u-boot-tools
Provides: kernel-modules-ipset-%flavour = %version-%release
Provides: kernel-modules-kvdo-%flavour = %version-%release
%if_enabled ccache
BuildRequires: ccache
%endif
%ifdef use_ccache
BuildRequires: ccache
%endif

%description
This package contains the Linux kernel %kernel_base_version that is used to boot and run
your system.

Most hardware drivers for this kernel are built as modules.  Some of
these drivers are built separately from the kernel; they are available
in separate packages (kernel-modules-*-%flavour).

%package -n kernel-headers-%flavour
Summary: Header files for the Linux kernel
Group: Development/Kernel
Requires: kernel-headers-common
AutoReqProv: nocpp
%if "%sub_flavour" == "def"
Provides: kernel-headers = %version
Provides: kernel-headers-%kernel_latest = %version-%release
%endif

%description -n kernel-headers-%flavour
This package makes Linux kernel headers corresponding to the Linux
kernel package %name-%version-%release available for building
userspace programs (if this version of headers is selected by
adjust_kernel_headers).

Since Linux 2.6.18 the kernel build system supports creation of
sanitized kernel headers for use in userspace (by deleting headers
which are not usable in userspace and removing #ifdef __KERNEL__
blocks from installed headers).  This package contains sanitized
headers instead of raw kernel headers which were present in some
previous versions of similar packages.

If possible, try to use glibc-kernheaders instead of this package.

%package -n kernel-headers-modules-%flavour
Summary: Headers and other files needed for building kernel modules
Group: Development/Kernel
Requires: gcc%kgcc_version
AutoReqProv: nocpp
%if "%sub_flavour" == "def"
Provides: kernel-headers-modules-%kernel_latest = %version-%release
%endif

%description -n kernel-headers-modules-%flavour
This package contains header files, Makefiles and other parts of the
Linux kernel build system which are needed to build kernel modules for
the Linux kernel package %name-%version-%release.

If you need to compile a third-party kernel module for the Linux
kernel package %name-%version-%release, install this package
and specify %kbuild_dir as the kernel source
directory.

%prep
%setup -cT -n kernel-image-%flavour-%kversion-%krelease
rm -rf kernel-source-%kernel_src_version
tar -xf %kernel_src/kernel-source-%kernel_src_version.tar
%setup -D -T -n kernel-image-%flavour-%kversion-%krelease/kernel-source-%kernel_src_version
%define _default_patch_flags -s
%autopatch -p1

# this file should be usable both with make and sh (for broken modules
# which do not use the kernel makefile system)
echo 'export GCC_VERSION=%kgcc_version' > gcc_version.inc

subst 's/EXTRAVERSION[[:space:]]*=.*/EXTRAVERSION = %kernel_extra_version-%flavour-%krelease/g' Makefile
subst 's/CC.*$(CROSS_COMPILE)gcc/CC         := $(shell echo $${GCC_USE_CCACHE:+ccache}) gcc-%kgcc_version/g' Makefile

# get rid of unwanted files resulting from patch fuzz
find . -name "*.orig" -delete -or -name "*~" -delete

c=.gear/signing-%flavour.pem
[ -s $c ] && cp $c certs/trusted.pem

%conf
banner build
export ARCH=%base_arch
KernelVer=%kversion-%flavour-%krelease
echo "Configuring Kernel $KernelVer"
%make_build mrproper
make -s kernelversion | grep -Fx '%kversion-%flavour-%krelease'

#configuration construction
%make_build defconfig sdm845.config misc.config pmos.config altlinux.config

%build
export ARCH=%base_arch
export NPROCS=%__nprocs
KernelVer=%kversion-%flavour-%krelease
echo "Building Kernel $KernelVer"
make -s kernelrelease | grep -Fx '%kversion-%flavour-%krelease'
%make_build %make_target || {
	%make %make_target V=1
	exit 1
}
%make_build scripts_gdb
%make_build modules || {
	%make modules V=1
	exit 1
}
%make_build dtbs

echo "Kernel built $KernelVer"

%install
banner install
export ARCH=%base_arch
KernelVer=%kversion-%flavour-%krelease

install -Dp -m644 System.map %buildroot/boot/System.map-$KernelVer
install -Dp -m644 %image_path \
	%buildroot/boot/vmlinuz-$KernelVer
install -Dp -m644 .config %buildroot/boot/config-$KernelVer

%make_build modules_install INSTALL_MOD_PATH=%buildroot

install -d %buildroot%modules_dir/updates

# Move some modules to kernel-image package tree
# rmi2-core deps
install -d %buildroot%modules_dir/kernel/drivers/media-core/
mv %buildroot%modules_dir/kernel/drivers/media/common/videobuf2/ %buildroot%modules_dir/kernel/drivers/media-core/
mv %buildroot%modules_dir/kernel/drivers/media/mc/ %buildroot%modules_dir/kernel/drivers/media-core/
mv %buildroot%modules_dir/kernel/drivers/media/v4l2-core/videodev.ko* %buildroot%modules_dir/kernel/drivers/media-core/
# other deps
mv %buildroot%modules_dir/kernel/drivers/media/rc/rc-core.ko* %buildroot%modules_dir/kernel/drivers/media-core/

make dtbs_install INSTALL_DTBS_PATH=%buildroot/boot/devicetree/$KernelVer

mkdir -p %buildroot%kbuild_dir/arch/%arch_dir
install -d %buildroot%kbuild_dir
cp -a include %buildroot%kbuild_dir/include
cp -a arch/%arch_dir/include %buildroot%kbuild_dir/arch/%arch_dir
# Delete CONFIG_ files and stray .cmds
find %buildroot%kbuild_dir/include/config -name '[0-9A-Z]*' -delete
find %buildroot%kbuild_dir -name '*.cmd' -delete

# drivers-headers install
install -d %buildroot%kbuild_dir/drivers/scsi
install -d %buildroot%kbuild_dir/drivers/md
install -d %buildroot%kbuild_dir/drivers/usb/core
install -d %buildroot%kbuild_dir/drivers/net/wireless
install -d %buildroot%kbuild_dir/net/mac80211
install -d %buildroot%kbuild_dir/kernel
install -d %buildroot%kbuild_dir/lib
cp -a drivers/md/dm*.h \
	%buildroot%kbuild_dir/drivers/md/
cp -a drivers/usb/core/*.h \
	%buildroot%kbuild_dir/drivers/usb/core/
cp -a drivers/net/wireless/Kconfig \
	%buildroot%kbuild_dir/drivers/net/wireless/
cp -a lib/hexdump.c %buildroot%kbuild_dir/lib/
cp -a kernel/workqueue.c %buildroot%kbuild_dir/kernel/
cp -a net/mac80211/ieee80211_i.h \
	%buildroot%kbuild_dir/net/mac80211/
cp -a net/mac80211/sta_info.h \
	%buildroot%kbuild_dir/net/mac80211/

# Remove -Werror from Makefile for external modules
sed -i '/^KBUILD_.* += -Werror$/,+2d' Makefile

# Install files required for building external modules (in addition to headers)
KbuildFiles="
	Makefile
	Module.symvers
	arch/%arch_dir/Makefile
	scripts/pnmtologo
	scripts/mod/modpost
	scripts/mkmakefile
	scripts/mkversion
	scripts/link-vmlinux.sh
	scripts/mod/mk_elfconfig
	scripts/kconfig/conf
	scripts/mkcompile_h
	scripts/makelst
	scripts/Makefile.*
	scripts/Makefile
	scripts/modules-check.sh
	scripts/Kbuild.include
	scripts/kallsyms
	scripts/genksyms/genksyms
	scripts/basic/fixdep
	scripts/basic/hash
	scripts/extract-ikconfig
	scripts/conmakehash
	scripts/checkversion.pl
	scripts/checkincludes.pl
	scripts/checkconfig.pl
	scripts/bin2c
	scripts/gcc-version.sh
	scripts/gcc-goto.sh
	scripts/module.lds
	scripts/recordmcount.pl
	scripts/recordmcount.h
	scripts/recordmcount.c
	scripts/recordmcount
	scripts/gcc-x86_*-has-stack-protector.sh
	scripts/module-common.c
	scripts/module-common.lds
	scripts/subarch.include
	scripts/depmod.sh
	scripts/gcc-plugins/*.so
	scripts/ld-version.sh
	scripts/pahole-flags.sh
	scripts/check-local-export
	tools/objtool/objtool

	.config
	.kernelrelease
	gcc_version.inc
	System.map
    arch/%arch_dir/kernel/module.lds
"
for f in $KbuildFiles; do
	[ -e "$f" ] || continue
	[ -x "$f" ] && mode=755 || mode=644
	install -Dp -m$mode "$f" %buildroot%kbuild_dir/"$f"
done
cp -a scripts/gdb -t %buildroot%kbuild_dir/scripts

# Fix symlinks to kernel sources in /lib/modules
rm -f %buildroot%modules_dir/{build,source}
ln -s %kbuild_dir %buildroot%modules_dir/build

# Provide kbuild directory with old name (without %%krelease)
ln -s "$(relative %kbuild_dir %old_kbuild_dir)" %buildroot%old_kbuild_dir

# Provide kernel headers for userspace
%make_build headers_install INSTALL_HDR_PATH=%buildroot%kheaders_dir

#provide symlink to autoconf.h for back compat
pushd %buildroot%old_kbuild_dir/include/linux
ln -s ../generated/autoconf.h
ln -s ../generated/utsrelease.h
ln -s ../generated/uapi/linux/version.h
popd

# ghostify *.bin files
truncate -s0 %buildroot%modules_dir/modules.*.bin

%files
/boot/vmlinuz-%kversion-%flavour-%krelease
/boot/System.map-%kversion-%flavour-%krelease
/boot/config-%kversion-%flavour-%krelease
%dir %modules_dir
%modules_dir/modules.alias
%modules_dir/modules.builtin
%modules_dir/modules.builtin.modinfo
%modules_dir/modules.dep
%modules_dir/modules.devname
%modules_dir/modules.order
%modules_dir/modules.*dep
%modules_dir/modules.symbols
%ghost %modules_dir/modules.*.bin
%defattr(0600,root,root,0700)
%modules_dir/updates
%modules_dir/kernel
%exclude %modules_dir/build
/boot/devicetree/%kversion-%flavour-%krelease

%files -n kernel-headers-%flavour
%kheaders_dir

%files -n kernel-headers-modules-%flavour
%kbuild_dir
%old_kbuild_dir
%dir %modules_dir/
%modules_dir/build

%changelog
* Tue Dec 22 2026 Anton Palgunov <toxblh@gmail.com> 7.1.0-alt1.rc1.op6t2
- local test build for OnePlus 6T (fajita):
  + imx371/imx376/imx519 camera fixes
  + sdm845-oneplus: qcom,cvd-v2.3 for q6voice
  + QSEECOM TEE driver (wrobelda/linux qcom-qseecom-tee) and
    Goodix SPI fingerprint driver (wrobelda/linux goodix-fp-spi),
    Henry Hiles' freezable listener, touch area and rmi4 wake patches,
    fajita fingerprint DT node, TEE_QSEECOM=m, INPUT_GOODIX_FP_SPI=m
  + nxp-nci: report MIFARE Classic, ISO 15693 polling, remove() deadlock fix, TAG-CMD and NDEF Type 4

* Wed Sep 30 2026 Vasiliy Doylov <neko@altlinux.org> 7.1.0-alt1.rc1
- Add USB OTG for oneplus-enchilada and oneplus-fajita

* Sun Jun 28 2026 Vasiliy Doylov <neko@altlinux.org> 7.1.0-alt0.rc1
- Initial build for ALT

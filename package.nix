{
  lib,
  fetchgit,
  llvmPackages_17,

  bc,
  bison,
  cpio,
  elfutils,
  flex,
  kmod,
  lz4,
  openssl,
  pahole,
  perl,
  pkg-config,
  python3Minimal,
  zlib,
}:

let
  inherit (llvmPackages_17) stdenv;

  images = [
    "Image"
    "Image.gz"
    "Image.lz4"
  ];
in
stdenv.mkDerivation {
  pname = "android-kernel-meizu-m2481";
  version = "6.1.25";

  src = fetchgit {
    url = "https://android.googlesource.com/kernel/common";
    tag = "android14-6.1-2023-06_r1";
    hash = "sha256-Z22So4+b5vNyNV0Inzp3Xp0p/OZc7LoVocNVDBTNCaI=";
    fetchSubmodules = false;
  };

  depsBuildBuild = [
    llvmPackages_17.clang
    pkg-config
  ];

  nativeBuildInputs = [
    bc
    bison
    cpio
    elfutils
    flex
    kmod
    llvmPackages_17.lld
    llvmPackages_17.llvm
    lz4
    openssl
    pahole
    perl
    python3Minimal
    zlib
  ];

  env = {
    KBUILD_BUILD_HOST = "nix";
    KBUILD_BUILD_USER = "android";
  };

  enableParallelBuilding = true;

  # Let Kbuild select the compiler and linker hardening flags.
  hardeningDisable = [ "all" ];

  makeFlags = [
    "CC=${stdenv.cc.targetPrefix}clang"
    "CROSS_COMPILE=${stdenv.hostPlatform.config}-"
  ];

  # Kbuild strips the modules before signing them.
  dontPatchELF = true;
  dontStrip = true;

  postPatch = ''
    patchShebangs --build scripts
  '';

  configurePhase = ''
    runHook preConfigure

    ROOT_DIR=$PWD KERNEL_DIR=. source ./build.config.gki.aarch64
    KBUILD_BUILD_TIMESTAMP=$(date -u -d "@$SOURCE_DATE_EPOCH")
    export ARCH LLVM KCFLAGS KBUILD_BUILD_TIMESTAMP
    export LOCALVERSION="-''${BRANCH%-*}-$KMI_GENERATION"
    make $makeFlags "''${makeFlagsArray[@]}" "$DEFCONFIG"

    runHook postConfigure
  '';

  buildFlags = images ++ [ "modules" ];

  installFlags = [
    "INSTALL_MOD_PATH=$(out)"
    "INSTALL_MOD_STRIP=1"
  ];
  installTargets = [ "modules_install" ];

  postInstall = ''
    rm "$out/lib/modules/$(<include/config/kernel.release)"/{build,source}
    (cd arch/arm64/boot && cp ${lib.escapeShellArgs images} "$out/")
    cp System.map Module.symvers include/config/kernel.release "$out/"
    cp .config "$out/kernel.config"
  '';

  meta = {
    description = "Android Generic Kernel Image and modules for arm64";
    homepage = "https://android.googlesource.com/kernel/common/";
    license = lib.licenses.gpl2Only;
    platforms = [ "aarch64-linux" ];
  };
}

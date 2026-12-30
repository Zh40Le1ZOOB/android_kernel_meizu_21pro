{
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/release-25.05";

  outputs =
    { nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;
      systems = lib.intersectLists lib.platforms.linux lib.systems.flakeExposed;
    in
    {
      packages = lib.genAttrs systems (system: rec {
        android-kernel-meizu-m2481 = import ./default.nix {
          pkgs = nixpkgs.legacyPackages.${system};
        };
        default = android-kernel-meizu-m2481;
      });
    };
}

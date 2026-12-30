{ pkgs ? import <nixpkgs> { } }:
pkgs.pkgsCross.aarch64-multiplatform.callPackage ./package.nix { }

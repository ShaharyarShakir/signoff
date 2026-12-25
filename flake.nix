{
  description = "signoff dev shell";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      python = pkgs.python314;
    in
    {
      devShells.${system}.default = pkgs.mkShell {
        packages = [
          python
          pkgs.uv
          pkgs.nodejs # nixpkgs' default Node is the current LTS
          pkgs.pnpm
          pkgs.postgresql # for psql, and the temporary database in backend/tests
        ];

        # Always use the Nix Python: uv's own downloads do not run on NixOS.
        UV_PYTHON_DOWNLOADS = "never";
        UV_PYTHON = "${python}/bin/python3";

        # Prebuilt Python wheels expect these shared libraries.
        LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath [
          pkgs.stdenv.cc.cc.lib
          pkgs.zlib
        ];

        shellHook = ''
          # Reject commits on main and pushes to it.
          git config core.hooksPath .githooks
          uv --version
          echo "pnpm $(pnpm --version)"
        '';
      };
    };
}

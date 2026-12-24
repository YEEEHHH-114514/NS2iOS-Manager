# NS2iOS Manager

[简体中文](README.md) · [Download v0.80 Standard Edition](https://github.com/YEEEHHH-114514/NS2iOS-Manager/releases/tag/v0.80) · [Report an issue](https://github.com/YEEEHHH-114514/NS2iOS-Manager/issues)

NS2iOS Manager is a Windows application for converting games for ns2ios, organizing your library, building an IPA with multiple game programs, and transferring game resources to an iPhone or iPad over USB.

## Install or update

The Standard Edition requires Windows 10 version 1903 or later on x64 and .NET Framework 4.8. It includes the conversion engine and a Python runtime. The application displays version `0.8`, and the Windows file version is `0.80.0.0`.

| Use case | Download |
| --- | --- |
| Fresh install or full in-place upgrade from Standard Edition 0.72, 0.74, or 0.8 | `NS2iOS-Manager-Setup-0.8-x64.exe` |
| Quick update for an existing Standard Edition 0.72, 0.74, or 0.8 installation | `NS2iOS-Manager-Update-0.8-x64.exe` |

Finish any active tasks and close NS2iOS Manager before updating. A fresh install uses an empty directory. An in-place upgrade detects the existing installation and preserves games, settings, the persistent game program library, and user data in the runtime directory. The installers are unsigned. Verify downloads against the SHA-256 checksums on the release page.

For the separate Library Edition, see the [v0.73 Library Edition release](https://github.com/YEEEHHH-114514/NS2iOS-Manager/releases/tag/v0.73).

## Get started

1. If you have an existing ns2ios installation, use **Import previous IPAs** (导入历史 IPA) to select a folder containing trusted IPA backups. The manager archives reusable game programs and leaves the original files in place.
2. Use **Add folder** (添加目录) to select an existing resource directory, or put converted games in the installation's `Converted` folder. Check which games are ready for packaging and which can be sent over USB.
3. Use **Incremental packaging** (一键增量打包) to build the IPA. Select **Open output folder** (打开输出目录) to find `ns2ios.ipa`. By default, packaging saves the IPA locally.

## Add a game to a device

To keep a game already installed on your device, first import an older IPA that contains its program. Add the new game to your local library, then build an IPA containing both programs. If the existing game's resources are already on the device, transfer only the resources for the new game.

- **USB transfer** — Install Apple device support software, connect and unlock the device, and trust the computer. Close the game on the device. Select a game with a local `romfs.img`, choose **Send to device via USB** (通过 USB 发送到设备), and confirm the destination.
- **AltServer installation** — Set up AltServer on Windows and connect one device. Enable the option to install the IPA through AltServer and transfer new resources after packaging. If automation fails, hold Shift while clicking the AltServer tray icon, then choose **Sideload .ipa**.
- **Existing library protection** — The AltServer workflow checks standard Title ID directories containing game resources and asks for confirmation when it encounters a resource directory with a nonstandard name. A missing or mismatched game program, or a failed read, can block installation. Back up your saves and previous IPA before installing manually.

Offline and installer tests passed for v0.80. AltServer sign-in and two-factor authentication were tested with mock Windows dialogs. Real Apple ID sign-in and in-place installation on an iPad still need device testing. [v0.80 release notes](https://github.com/YEEEHHH-114514/NS2iOS-Manager/releases/tag/v0.80)

## Troubleshooting

**Why can't I build an IPA when I have an IMG file?**  
An IMG file contains game resources. Packaging also requires the matching game program, which you can recover from a trusted previous IPA. Back up `Runtime/GameLibrary` when moving to another PC.

**Why can I build an IPA but can't send resources over USB?**  
Check that the resource folder is indexed, the device is paired, and ns2ios exposes its shared Documents folder. USB transfer sends resources from the PC to the device. Back up saves separately.

**What should I include in an issue?**  
Include the manager version, Windows version, device model and OS version, steps to reproduce, and the error message. Redact personal paths and device identifiers. Keep account details, keys, game files, and saves private. [GitHub Issues](https://github.com/YEEEHHH-114514/NS2iOS-Manager/issues)

## Build from source

Use Windows x64, Windows PowerShell 5.1, .NET Framework 4.8, and Inno Setup. Run these steps from the repository root.

1. Place Inno Setup under `build/Inno`. Save the CPython 3.14.5 Windows x64 embeddable package as `build/python.zip`. The build script checks its hash.
2. Prepare the upstream `versions` and `python-deps` directories under the sibling folder `../ns2ios-packer-data`. Place `lupa-2.9-cp314-cp314-win_amd64.whl` under `vendor`.
3. Use CPython 3.14 x64 to restore the USB dependencies.

   ```powershell
   python -m pip install --no-deps --target build/Transfer -r usb-packages.txt
   ```

4. In Windows PowerShell, run `.\build.ps1` to build the full installer. After the first full build, run `.\build_update.ps1` to build the Standard Edition quick updater. Both write to `dist`.

The full installer excludes the screenshot directory from the upstream documentation. To verify that the bundled engine is detected and can package a test fixture, run the following command after building.

```powershell
build/App/Runtime/python.exe -B -X utf8 test_bundle.py build/App/Runtime
```

## Acknowledgments

- The project uses the nxnative application shell and retains the upstream license notice. [nxnative](https://github.com/seedds/nxnative) · [Upstream license](LICENSE-nxnative.txt)
- The packaging workflow integrates `ns2ios-packer` from ns2ios-shell. [ns2ios-shell](https://github.com/xinerqu/ns2ios-shell)
- USB communication uses pymobiledevice3. Component details are available under `Runtime/Transfer` in the installation directory. [pymobiledevice3](https://github.com/doronz88/pymobiledevice3)

## Disclaimer

NS2iOS Manager is an independent project with no affiliation with Nintendo or any game developer or publisher. The source repository is distributed without game images, saved games, console firmware, or keys, including `prod.keys` and `title.keys`. Use the software only with content you have the right to use.

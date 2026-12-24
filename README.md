# NS2iOS Manager

在 Windows 上转换游戏、整理 ns2ios 游戏库、合并已有游戏程序，并通过 USB 把资源发送到 iPhone 或 iPad。

[English](README.en.md)

[下载 0.80 标准版](https://github.com/YEEEHHH-114514/NS2iOS-Manager/releases/tag/v0.80) · [0.80 更新说明](RELEASE-0.80.md) · [反馈问题](https://github.com/YEEEHHH-114514/NS2iOS-Manager/issues)

**0.80 标准版**内置转换引擎和 Python 运行环境，支持全新安装或原地升级已有的 0.72、0.74 标准版。界面显示 `0.8`。旧版 Library 用户可访问 [0.73 Library 发布页](https://github.com/YEEEHHH-114514/NS2iOS-Manager/releases/tag/v0.73)。


## 第一次使用

1. 在 Releases 下载 `NS2iOS-Manager-Setup-0.8-x64.exe`。首次安装请选择空目录。已安装标准版的用户也可使用 `NS2iOS-Manager-Update-0.8-x64.exe` 快速更新。支持 Windows 10 1903 及以上 x64 系统，需要 .NET Framework 4.8，无需另装 Python。安装包未签名，可对照发布页的 SHA-256 校验下载文件。
2. 如果已有旧版 ns2ios，在「导入历史 IPA」中选择可信备份所在文件夹。管理器会归档可复用的游戏程序，原文件保持不变。
3. 点击「添加目录」选中已有游戏资源目录，或把已转换的游戏放进安装目录下的 `Converted`。核对列表中的「可打包」和「可通过 USB 发送」数量。
4. 点击「一键增量打包」，再通过「打开输出目录」查看生成的 `ns2ios.ipa`。默认只生成本地文件。

## 给设备增加一款游戏

假设设备上已有 A，电脑上刚添加 B。先导入包含 A 的历史 IPA，再把 B 的程序加入本地库，打包时就能合并 A 和 B。**游戏程序放在 IPA 中，大容量资源单独传输。** 如果 A 的资源还在设备上，只需补传 B。

- **发送资源**　安装 Apple 设备支持服务，用数据线连接已安装 ns2ios 的设备，解锁并信任电脑。退出游戏，选中有本地 `romfs.img` 的游戏，点击「通过 USB 发送到设备」，核对目标后开始传输。可在窗口查看进度。
- **覆盖安装**　如需联动 AltServer，先在电脑上配置好 AltServer，只连接一台设备，再勾选「打包后用 AltServer 覆盖安装并发送新增资源」。签名过程可能需要本人确认。
- **保护旧游戏**　联动安装会检查有游戏资源的标准 Title ID 目录，并对带游戏资源的非标准目录请求确认。受保护游戏缺少对应程序、版本不匹配或读取失败时会阻止安装。用其他工具手动安装前请先备份存档及旧 IPA。

## 常见问题

**为什么有 IMG 仍然无法打包？**  
IMG 是资源文件。生成 IPA 还需要对应的游戏程序，可以从可信的历史库模式 IPA 恢复。永久程序库保存在 `Runtime/GameLibrary`，迁移电脑前请一并备份。

**为什么能打包却不能发送？**  
检查是否已添加资源所在目录、设备是否已配对，以及 ns2ios 是否开放共享文稿。管理器只从电脑向设备发送资源，不会自动备份存档。

**如何反馈问题？**  
请在 Issues 中说明管理器版本、Windows 版本、设备型号、系统版本、操作步骤和报错。请隐去个人路径与设备标识，不要上传游戏文件、账号信息、密钥或存档。

## 从源码构建

使用 Windows x64、Windows PowerShell 5.1、.NET Framework 4.8 和 Inno Setup。应用源码、安装脚本与图标生成脚本位于仓库根目录。

1. 将 Inno Setup 工具放到 `build/Inno`，将构建脚本校验的 CPython 3.14.5 Windows x64 嵌入包放到 `build/python.zip`。
2. 在相邻目录 `../ns2ios-packer-data` 准备上游 `versions` 和 `python-deps`，在 `vendor` 准备 `lupa-2.9-cp314-cp314-win_amd64.whl`。
3. 用 CPython 3.14 x64 运行 `python -m pip install --no-deps --target build/Transfer -r usb-packages.txt`，恢复 USB 组件。
4. 用 Windows PowerShell 运行 `.\build.ps1`。完整安装包输出到 `dist`。运行 `.\build_update.ps1` 可编译标准版快速更新包。

安装器排除上游文档的截图目录。用 `build/App/Runtime/python.exe -B -X utf8 test_bundle.py build/App/Runtime` 可以验证转换引擎的发现和打包流程。

## 致谢

- 本项目使用相关应用壳，并保留上游许可文件。 [nxnative](https://github.com/seedds/nxnative) · [上游许可](LICENSE-nxnative.txt)
- 本项目集成 `ns2ios-packer` 作为打包工具。 [ns2ios-shell](https://github.com/xinerqu/ns2ios-shell)
- 本项目使用设备通信组件。组件信息见安装目录下的 `Runtime/Transfer`。 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3)

本项目与任天堂及任何游戏开发商或发行商无关联。仓库中的项目源码不附带游戏镜像、存档、固件或密钥。请仅管理自己有权使用的内容。


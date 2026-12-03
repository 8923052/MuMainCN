# MuMainCN

`sven-n/MuMain` 的中文客户端补丁构建仓库。

本仓库**不保存上游源码**，只保存中文汉化资产和构建工作流。每次构建时，工作流自动解析上游最新的 `vX.Y.Z` 版本，克隆该 tag 的源码与子模块到临时目录，注入中文文本后编译，最后生成可直接覆盖客户端的补丁包。

## 仓库结构

```text
.github/workflows/zhcn-build.yml   手动构建、打包、发布
zh-cn/Localization/*.resx          UI 字符串 overlay，编译时编入 Main.exe
zh-cn/Data/**/*.json               数据层中文补丁，构建前注入
zh-cn/Data/Local/Eng/*.bmd         legacy 文本中文补丁，打包时覆盖
zh-cn/source/                     翻译原稿与词典
zh-cn/tools/                      补丁与 bmd 生成工具
zh-cn/inject_zhcn.py              数据层 JSON 注入器
zh-cn/README.md                   汉化资产完整说明
```

详细的四项汉化通道、生成顺序与原版校验点见 [`zh-cn/README.md`](zh-cn/README.md)。

## 构建与发布

在 Actions 中运行 **Build zh-CN Main**：

- 默认只上传 Actions artifact；
- 勾选 `publish` 才会创建 GitHub Release；
- 所有构建全局串行，避免 tag 冲突。

每次构建会：

1. 从 `sven-n/MuMain` 的 releases 中取最新 `vX.Y.Z`；
2. `git clone --depth 1 --branch <tag>` 拉取该版本源码；
3. 初始化子模块；
4. 把 `zh-cn/Data` 注入临时源码树的 `src/bin/Data`；
5. 用 `zh-cn/patches/config_portable.py` 让 `Main.exe` 直接读取客户端根目录的 `config.ini`（首次启动从 `config.ini.template` 生成，不写 `%APPDATA%\MuMain\`）；
6. 用 `MU_LOCALIZATION_OVERLAY_DIR=zh-cn/Localization` 编译 Windows x64 Release；
7. 删除 `Main.map`、`Main.pdb`、`MuClient.lib`；
8. 按客户端根目录结构打包；
9. 发布。

发布说明会自动带上该上游版本对应的 Data 包信息：Data release 页面、压缩包文件名、压缩包直链和 `.sha256` 校验文件直链。这些信息来自上游 release 的 `Compatible game data` 段落和对应 Data release 的 assets。

## 产物结构

产物形如：

```text
MuMain-zhcn-windows-x64-patch-<tag>.tar.gz
```

解压后直接覆盖到已安装的同版本客户端根目录：

```text
Main.exe
*.dll
Data/
  Items/
  Monsters/
  Maps/
  Buffs/
  Local/Eng/*.bmd
shaders/
config.ini.template
MuMainIcon.png
```

补丁包不包含 `src/bin/Data/`，也不包含 `Main.map`、`Main.pdb`、`MuClient.lib`。

`config.ini` 直接放在客户端根目录，首次启动从随包附带的 `config.ini.template` 生成；日志、聊天宏和截图仍留在 `%APPDATA%\MuMain\`。已存在的 AppData 配置会被忽略，升级前如需保留旧设置请手工复制。

## 版本命名

tag 由上游版本加时间戳组成，时间按 UTC+8：

```text
v1.50.0-zhcn-202612030935
```

同一 tag 已存在时递增：

```text
v1.50.0-zhcn-202612030935-1
v1.50.0-zhcn-202612030935-2
```

旧 Release 不会被删除或覆盖。Release 说明会记录上游版本与源码 commit。

上游版本从 release 列表中筛选正式发布的 `vX.Y.Z`（排除 prerelease / draft），不使用 `releases/latest` 快捷接口；Data 包信息严格从该版本 release notes 读取，与本次检出的源码 tag 一一对应。



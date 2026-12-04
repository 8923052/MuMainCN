# zh-CN 汉化层

这个目录存放本仓库的全部汉化内容。**上游源码不保存在本仓库**；构建时临时拉取上游对应 tag 的源码，
再把这里的汉化注入临时树，所以不需要 merge upstream，也不会产生冲突。

## 目录

```
zh-cn/
├── Localization/              resx overlay，构建时经 -DMU_LOCALIZATION_OVERLAY_DIR 生效
│   ├── Game.zh-CN.resx        UI 文本
│   ├── Dialog.zh-CN.resx      NPC 对话
│   └── Metadata.zh-CN.resx    物品悬浮框字段
├── Data/                      补丁数据，构建/打包时使用
│   ├── Items/ Monsters/ Maps/ ...   数据层 json 补丁，inject_zhcn.py 注入
│   └── Local/Eng/*.bmd              汉化后的 legacy bmd，随补丁包覆盖
├── source/                    翻译原稿（生成器的输入）
│   ├── manual-zh.json         手工翻译（resx 补漏）
│   └── data-zh.json           数据层英文→中文词典
├── tools/
│   ├── merge_resx.py          从上游 resx + 中文草案生成 overlay
│   ├── gen_patch.py           从汉化技能语料生成数据补丁
│   ├── gen_data_patch.py      从 data-zh.json 词典生成路径补丁
│   ├── bmd_utf8.py            bmd 的 UTF-8 槽位读写（复用技能包 bmdlib 的加密/CRC）
│   └── gen_bmd.py             从语料生成 8 类中文 bmd
├── inject_zhcn.py             把 Data/ 补丁注入 src/bin/Data
├── audit/                     审计输出（孤儿 key、缺失 key），由脚本生成
└── README.md
```

## 两条通道

### 1. resx（UI 文本，编进 exe）

MuMain 用 ResxGen 把 `src/Localization/<Group>.<locale>.resx` 生成 C++ 访问器再编译，
没有运行时旁路，所以这里的内容**改完必须重新编译**。

上游原生支持 overlay：

```
-DMU_LOCALIZATION_OVERLAY_DIR=<仓库>/zh-cn/Localization
```

规则（见 `docs/translation-system.md`）：

- 同名文件里出现的 key 覆盖上游原文；
- 上游默认语言（`en`）里没有的 key 会告警并跳过 —— 这是漂移检测，每次构建都会告诉你哪几条翻译失效了；
- 输入目录没有的 locale 文件，会把该 locale 加进这个组。

**overlay 里只能放 `en` 已有的 key。** 上游新增文案时，构建日志会提示，你补对应条目即可。
`resx` 的 key 已是稳定标识符（不是英文原文），上游改文案不会让翻译失效。

重新生成三组 overlay（改了上游 resx 或翻译稿后）：

```bash
for g in Game Dialog Metadata; do
  python zh-cn/tools/merge_resx.py --src src/Localization --group $g \
    --out zh-cn/Localization --audit zh-cn/audit --manual zh-cn/source/manual-zh.json
done
```

### 2. 数据层 json（运行时加载，从补丁包覆盖）

`src/bin/Data/**` 的 json 里，文本是 `{"en": "...", "zh-CN": "..."}` 形式。
数据没有 overlay 机制，所以用补丁文件 + 构建前注入。

补丁文件结构镜像目标文件，只保留需要中文的节点：

```json
{
  "_key": { "warps": "index" },
  "warps": [
    { "index": 1, "name": { "zh-CN": "竞技场" } }
  ]
}
```

`_key` 声明数组用哪个字段对齐。**这一步不能省**：按索引对齐时，上游插入一条数据，
后面翻译就全错位。`Warps.json` 里 index 31 的英文被拼成 `Elveland`（正确是 `Elbeland`），
按名字匹配同样会漏。怪物数组用嵌套锚点 `numbers[0].number`（`model` 有 54 个重复）。

条目也可以用 `_paths` 按相对路径寻址，避免给变长描述数组补空位：

```json
{ "number": 42, "_paths": { "description[0].text": "中文" } }
```

生成补丁（顺序不能反：`gen_patch.py` 建基础，`gen_data_patch.py` 按锚点合并）：

```bash
python zh-cn/tools/gen_patch.py --corpus <mu-zhcn-localization 目录>
python zh-cn/tools/gen_data_patch.py
python zh-cn/tools/gen_skill_names.py --corpus <mu-zhcn-localization 目录>   # 技能名按 id 取语料，避免词典串名
```

## 上游数据快照与校验

`zh-cn/upstream/Data` 是上游 **最新发行版 tag** 里 `src/bin/Data` 中**可汉化的那部分**
（只有 `*.json`，约 3.3 MB；纹理、模型、音效、`Data/Local/Eng/*.bmd` 都不入库）。
必须按 tag 抽取而不是按分支：我们发布的是发行版构建，分支上的数据结构随时会变。

```bash
python zh-cn/tools/extract_upstream.py                       # 检出最新 v* tag 抽取，抽完自动恢复原分支
python zh-cn/tools/extract_upstream.py --tag v1.50.0         # 指定 tag
python zh-cn/tools/validate_zhcn.py --corpus ../mu-zhcn-localization   # 对着快照校验
```

`extract_upstream.py` 会先确认上游工作树干净，`git checkout --detach <tag>` 后复制
`src/bin/Data/**/*.json`，写入 `zh-cn/upstream/VERSION.json`（tag / commit / 日期 / 文件数），
**最后无论成败都会切回原来的分支**（默认 `main`）。

校验项：补丁节点是否都能落到上游（上游改结构会在这里暴露）、注入后是否出现只有 `zh-CN`
没有 `en` 的节点、物品名与 S6 `item.txt` 是否逐条一致、模板变量与汉字之间是否留空格、
还有多少文本没翻译。结果写成 `zh-cn/audit/上游校验报告.md`；
前两项或 S6 有差异时返回非 0，可作为 CI 的构建前置门禁。

输出编码：脚本在 `main()` 里把 stdout/stderr 重配成 UTF-8。CI 的步骤输出是管道，Python
会退回 ANSI 代码页（Windows runner 上是 cp1252），`print()` 中文直接抛 `UnicodeEncodeError`
把构建打挂；workflow 顶层同时设了 `PYTHONUTF8=1` / `PYTHONIOENCODING=utf-8` 兜底。
本地想复现这种情况：`PYTHONIOENCODING=cp1252 python zh-cn/tools/validate_zhcn.py`。

注入：

```bash
python zh-cn/inject_zhcn.py            # 只补充缺失的 zh-CN
python zh-cn/inject_zhcn.py --overwrite # 连已有的 zh-CN 一起覆盖
python zh-cn/inject_zhcn.py --dry-run   # 只看统计
```

脚本是幂等的，重复执行结果一致。本地调试时默认保留已有的 `zh-CN`；但上游 `src/bin/Data` 自带一套较旧的 zh-CN，所以 **CI 构建必须带 `--overwrite`**（见 `.github/workflows/zhcn-build.yml`），让审计过的 `zh-cn/Data` 成为构建和补丁包的唯一中文来源。补丁只能填写上游已存在的文本节点；上游缺省的可选节点（如部分 Buff 的 `description`）不要补建，否则新节点没有 `en` 字段，客户端会拒绝加载。

补丁里不要用 `_paths.name` 去覆盖镜像的 `name.zh-CN`：物品/怪物名由 `gen_patch.py` 按官方语料（S6）写入，`_paths` 在注入时排在后、会静默盖掉语料名。`tools/gen_data_patch.py` 现已内置保护（目标条目已有 `name.zh-CN` 时不再输出 `name` 覆盖），手工编辑补丁时同样适用。

**注意：注入会改 `src/bin/Data/` 下的文件，让工作树变脏。** 这是构建中间态，不要提交：

```bash
git checkout -- src/bin/Data
```

## 构建与发布

`.github/workflows/zhcn-build.yml` 手动触发（Actions → Build zh-CN Main → Run workflow）。
`publish` 勾上才会发 Release；不勾只上传 Actions artifact。

产物是**客户端补丁包** `MuMain-zhcn-windows-x64-patch-<tag>.tar.gz`：

```
Main.exe + 运行 DLL          ← 中文 UI 已编进 exe
Data/**/*.json               ← 只含本次改动的中文文本文件（约 1.6 MB）
Data/Local/Eng/*.bmd          ← 8 类汉化 bmd（约 824 KB）
```

JSON 补丁会去掉仓库前缀，全部落在客户端根目录的 `Data/` 下；补丁包里不会出现 `src/bin/Data/`。

打包前会剔除 `Main.map`、`Main.pdb`、`MuClient.lib`，这些是编译中间产物，不会进入补丁包。

解压到已安装客户端根目录，覆盖 `Main.exe` 和对应 `Data/` 文件即可。字体不用带：
客户端加载的是 `fonts/NotoSansSC-Regular.otf` / `NotoSansSC-Bold.otf`，上游已提供。

版本 tag 取上游最新 release，加 `-zhcn-<YYYYMMDDHHmm>` 后缀，时间按 UTC+8，例如上游 `v1.50.0` → `v1.50.0-zhcn-202612021831`。
如果同一 tag 已发布，会继续追加 `-1`、`-2`，例如 `v1.50.0-zhcn-202612021831-1`。旧 Release 不再删除或覆盖。

本地构建只比上游多两个参数：

```
-DENABLE_EDITOR=OFF
-DMU_LOCALIZATION_OVERLAY_DIR=<仓库绝对路径>/zh-cn/Localization
```

构建前先跑一次 `python zh-cn/inject_zhcn.py`。

## 更新上游

```bash
git fetch upstream
git merge upstream/main
git push origin main
```

预期无冲突。若上游动过 resx，构建日志会列出失效的 key，只补那几条。
上游新增数据节点时，重新跑两个 `gen_*.py` + `inject_zhcn.py --dry-run` 看覆盖率。
若上游改了 bmd 结构（记录步长/槽位），跑 `gen_bmd.py` 前先更新 `bmd_utf8.py` 的 profile，
并用 `bmdlib` 验证读写的字节往返一致。

## 覆盖现状

| 通道 | 状态 |
|---|---|
| `Game.zh-CN.resx` | 3155+ / 3225，剩余为单字母快捷键、纯格式串等刻意跳过项 |
| `Dialog.zh-CN.resx` | 233/233（语料按 Text_N 编号对齐） |
| `Metadata.zh-CN.resx` | 59/59 |
| 数据层 json | 2310 个文本节点，真实文本 0 缺口；剩余 135 为 `{name}` 模板占位符 |
| legacy bmd（8 类） | 4231 条中文，见下 |
| `Editor.zh-CN.resx` | 玩家版不需要，跳过 |

### legacy bmd（已纳入补丁包）

客户端仍在使用 `Data/Local/<ML>/` 下的 bmd，`<ML>` 来自 INI 的 `LanguageSelection`（默认 Eng）。
这些 bmd 里的文本**全部由 `ConvertFromUtf8` 解码**（`MultiLanguage.cpp:60`），所以是 UTF-8。
补丁包直接覆盖 `Local/Eng/` 下的同名文件，无需改 INI、无需另建 Chs 目录。

生成：`python zh-cn/tools/gen_bmd.py --corpus <mu-zhcn-localization 目录>`，
输出到 `zh-cn/Data/Local/Eng/`，打包时并入 `Data/Local/Eng/`。
`bmd_utf8.py` 复用汉化技能包的 `bmdlib.py`（XOR/CRC 算法一致），只把文本槽读写换成 UTF-8。

| 文件 | 条数 | 玩家可见处 | 对齐 |
|---|---|---|---|
| `skill_eng.bmd` | 399 | 技能栏、Buff 条、技能/物品 tooltip | `index`（stride 108 / cap 50） |
| `QuestWords_eng.bmd` | 2288 | 任务对话 | `id`（stream 格式） |
| `Quest_eng.bmd` | 7 | 任务标题 | `record` |
| `socketitem_eng.bmd` | 32 | 背包镶嵌属性 | `record` |
| `itemsetoption_eng.bmd` | 49 | 物品 tooltip 套装名 | `record` |
| `JewelOfHarmonyOption_eng.bmd` | 19 | 和谐宝石选项 | `record` |
| `MasterSkillTooltip_eng.bmd` | 1360 | 大师技能说明 | `record` × 6 槽 |
| `slide_eng.bmd` | 77 | 开场提示文字 | `entry` @ offset 16 |

生成物已验证：文件大小/记录数/id 序列与原版一致，UTF-8 解码无乱码，CRC key 与客户端
逐一核对（Skill `0x5A18`、ItemSetOption `0xA2F1`、MasterTooltip `0x2BC1`）。
未纳入的 `Minimap_*.bmd`（地图坐标点）和 `ImgsMapName/*.ozt`（图像）不含显示文本。

`Game.zh-CN1.resx` 是 `Game.zh-CN.resx` 的旧来源，内容已合并，**不要提交它**：
`zh-CN1` 不是合法的 BCP-47 码，会被 ResxGen 当成一个独立语言暴露出去。

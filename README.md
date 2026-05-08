# Saddle OCR 客户端

一款面向表格型文档的 OCR 识别与导出工具，支持将图片/PDF 识别为 Word、Excel、TXT，并尽量保持原始版面结构。

## 新特性 (v1.1.0)

✨ **大文件智能处理**
- 自动检测文件大小，超过 50MB 自动切换分页模式
- 多级图片压缩策略，避免 413 错误
- 单页失败不影响其他页面继续处理

✨ **性能优化**
- 支持处理 100MB+ 的大型 PDF 扫描件
- 改进的进度反馈和日志系统
- 更智能的 PDF 处理策略选择

详见 [OPTIMIZATION_NOTES.md](OPTIMIZATION_NOTES.md)

## 使用方式

### 运行前准备

1. 安装依赖

```
pip install -r requirements.txt
```

2. 启动程序

```
python main.py
```

也可以直接运行已打包的 `dist/Saddle/Saddle.exe`。

### 开发环境搭建

```bash
# 创建虚拟环境
python -m venv venv
venv\Scripts\activate

# 安装依赖（包含开发工具）
pip install -r requirements.txt

# 运行测试
python -m pytest tests/ -v

# 代码检查
ruff check .

# 类型检查
mypy core/ ui/
```

### 打包为可执行文件

```bash
# 目录模式（推荐，启动快）
python build_tool.py --mode=onedir --clean=keep

# 单文件模式（单个 exe，启动慢）
python build_tool.py --mode=onefile --clean=keep

# 输出位置：dist/Saddle/（onedir）或 dist/Saddle.exe（onefile）
```

打包脚本会自动检测 `tkinterdnd2` 的 tkdnd 路径，无需手动修改 spec 文件。

### 配置与使用流程

1. 首次启动会提示配置 API URL 与 Access Token，在“设置”中填写后保存  
2. 拖拽或点击“添加文件/添加文件夹”导入图片或 PDF  
3. 选择导出格式（Word/Excel/Txt）  
4. 点击“开始”执行识别  
5. 在列表中双击“打开结果”查看输出

### 支持的输入与输出

- 输入格式：PDF、JPG、JPEG、PNG、BMP  
- 输出格式：Word（.docx）、Excel（.xlsx）、Txt（.txt）  
- 输出目录：默认使用 “源目录_ocr”，也可在设置中开启自定义输出目录  
- 配置文件：保存在运行目录下的 `config.json`

## 优点

- 表格优先策略：HTML 表格优先输出，降低表格与正文混排的错位  
- 版面重建：基于块分组与排序进行版面还原，减少行内错乱  
- 重复抑制：对表格区文本与正文进行去重处理，输出更干净  
- 多格式导出：一次识别即可导出 Word/Excel/Txt  
- 交互友好：拖拽上传、任务列表、状态进度与日志面板

## 代码结构

```
PaddleOCR_Client/
├─ main.py                 # 程序入口
├─ core/
│  ├─ config_manager.py    # 配置读写
│  └─ saddle_engine.py     # OCR 调用、解析与导出核心逻辑
├─ ui/
│  ├─ main_window.py       # 主界面与交互逻辑
│  └─ image/               # UI 截图资源
├─ tests/                  # 单元测试
├─ _verification/          # 验证脚本与样例输出
├─ requirements.txt        # 依赖列表
├─ pyproject.toml          # ruff / mypy 配置
├─ build_tool.py           # 打包脚本（推荐使用）
└─ Saddle.spec             # PyInstaller spec（由 build_tool.py 生成）
```

## 后续展望

- 复杂表格与多表混排的进一步稳定化（跨行列、分区合并）
- 标题/正文/注释的语义分层与模板化导出
- 更完整的表格连续性处理（跨页表格衔接）
- 引入更多 OCR 模型选择与场景适配
- 增强 PDF 原生解析与图片增强策略

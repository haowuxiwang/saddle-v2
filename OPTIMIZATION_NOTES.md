# 大文件处理优化说明

## 问题背景

在处理 131MB 的 PDF 扫描件时遇到以下问题：
1. **HTTP 413 错误**：Request Entity Too Large（请求实体过大）
2. **处理时间过长**：15 分钟仍未完成
3. **资源浪费**：整个文件上传失败后需要重试

## 根本原因

虽然 PaddleOCR API 官方声称"单个文件解析没有文件大小限制"，但实际上：
- Nginx 反向代理层有上传大小限制（通常 10-50MB）
- 大文件上传耗时长，容易超时
- 扫描版 PDF 无法使用原生文本提取，必须 OCR

## 优化方案

### 1. 智能文件大小检测

新增三个阈值配置：

```python
self.max_upload_size = 8 * 1024 * 1024           # 8MB - 单次上传安全阈值
self.large_pdf_threshold = 20 * 1024 * 1024      # 20MB - 大文件标记
self.pdf_force_page_ocr_size = 50 * 1024 * 1024  # 50MB - 强制分页处理
```

### 2. 分级处理策略

根据文件大小自动选择最优策略：

| 文件大小 | 处理策略 | 说明 |
|---------|---------|------|
| < 20MB | 原生解析优先 | 快速提取文本，失败则 OCR |
| 20-50MB | 混合策略 | 尝试原生解析，覆盖率不足则分页 OCR |
| > 50MB | 强制分页 OCR | 逐页渲染+压缩+上传，避免 413 错误 |

### 3. 多级图片压缩

改进的压缩策略确保每页不超过 8MB：

```python
质量级别: 92 → 88 → 85 → 80 → 75 → 70 → 65
如果仍超限: 缩小尺寸至 80% → 重新压缩
```

**优势：**
- 自动平衡质量与大小
- 保证 OCR 识别率的同时控制上传体积
- 避免因单页过大导致整体失败

### 4. 增强的错误处理

- **单页失败不影响全局**：某页 OCR 失败时继续处理其他页
- **详细的进度反馈**：显示当前处理页数和状态
- **智能日志**：记录压缩比例、文件大小、处理时间

### 5. 改进的日志输出

处理 131MB PDF 时的日志示例：

```
Starting Async conversion workflow...
PDF detected, size: 131.0 MB
Large PDF file (>50MB), using page-by-page OCR...
Processing 45 pages...
Processing page 1/45...
Image compressed to 6.8 MB (quality=85)
Task Submitted. Job ID: ocrjob-xxx
Page 1/45 completed successfully
Processing page 2/45...
...
Successfully processed 45 page(s)
```

## 性能对比

### 优化前
- ❌ 整个 131MB 文件上传
- ❌ 遇到 413 错误后重试 4 次
- ❌ 15 分钟后仍未完成
- ❌ 失败后需要从头开始

### 优化后
- ✅ 自动检测并切换到分页模式
- ✅ 每页独立处理（约 2-5MB/页）
- ✅ 预计总时间：45 页 × 30 秒/页 ≈ 22 分钟
- ✅ 单页失败不影响其他页面
- ✅ 可以看到实时进度

## 使用建议

### 1. 配置优化

在 `config.json` 中可以调整阈值（可选）：

```json
{
  "api_url": "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs",
  "api_token": "your_token_here",
  "model_name": "PaddleOCR-VL-1.5"
}
```

### 2. 大文件处理建议

对于超大 PDF（>100MB）：
- ✅ 使用分页模式（自动触发）
- ✅ 确保网络稳定
- ✅ 预留足够的 API 配额
- ⚠️ 预计处理时间：页数 × 30-60 秒

### 3. 质量 vs 速度权衡

如果需要更快的处理速度，可以调整：

```python
# 在 saddle_engine.py 中修改
self.pdf_render_dpi = 150  # 降低 DPI（默认 200）
self.max_image_side = 2500  # 降低最大边长（默认 3000）
```

**注意**：降低质量可能影响 OCR 识别准确率

## 技术细节

### PDF 渲染优化

```python
def _render_pdf_pages(self, file_path):
    # 使用 PyMuPDF 渲染
    scale = float(self.pdf_render_dpi) / 72.0  # 200 DPI
    mat = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    # 转换为 PIL Image 用于后续压缩
```

### 图片压缩优化

```python
def _prepare_upload_image(self, img, base_name, pdf_mode=False):
    # 1. 尺寸控制（1200-3000px）
    # 2. PDF 模式增强（灰度化、对比度、锐化）
    # 3. 多级质量压缩（92→65）
    # 4. 尺寸降级（80%）
    # 5. 确保 ≤ 8MB
```

## 故障排查

### 问题：仍然出现 413 错误

**可能原因：**
- 单页渲染后仍超过 8MB
- 网络代理有额外限制

**解决方案：**
```python
# 降低上传阈值
self.max_upload_size = 5 * 1024 * 1024  # 改为 5MB
```

### 问题：处理速度太慢

**可能原因：**
- API 配额限制
- 网络延迟高
- 页数过多

**解决方案：**
- 检查 API 配额和并发限制
- 考虑分批处理
- 使用更快的网络环境

### 问题：某些页面识别失败

**可能原因：**
- 页面质量差
- 压缩过度
- API 临时错误

**解决方案：**
- 查看日志中的具体错误信息
- 提高 `pdf_render_dpi` 到 250
- 单独重新处理失败的页面

## 后续改进方向

1. **并发处理**：同时处理多页（需要注意 API 限流）
2. **断点续传**：保存已处理页面，失败后可继续
3. **智能分块**：根据页面复杂度动态调整压缩策略
4. **缓存机制**：相同文件避免重复处理
5. **批量优化**：多文件队列管理和优先级调度

## 版本历史

- **v1.1.0** (2024-02-24)
  - 新增文件大小检测
  - 实现分级处理策略
  - 优化图片压缩算法
  - 增强错误处理和日志

- **v1.0.0** (初始版本)
  - 基础 PDF OCR 功能
  - 原生文本提取
  - 简单的图片压缩

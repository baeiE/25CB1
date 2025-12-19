/**
 * 数据导出工具
 * 支持导出 CSV、JSON、图表截图等
 */

const ExportUtils = {
    /**
     * 导出为 JSON
     */
    exportJSON(data, filename) {
        const json = JSON.stringify(data, null, 2);
        this.downloadFile(json, filename || `export-${Date.now()}.json`, 'application/json');
    },

    /**
     * 导出为 CSV
     */
    exportCSV(data, filename) {
        const csv = this.convertToCSV(data);
        this.downloadFile(csv, filename || `export-${Date.now()}.csv`, 'text/csv;charset=utf-8;');
    },

    /**
     * 转换为 CSV 格式
     */
    convertToCSV(data) {
        if (!Array.isArray(data) || data.length === 0) {
            return '';
        }

        // 获取表头
        const headers = Object.keys(data[0]);
        
        // 转换为 CSV 行
        const rows = data.map(row => 
            headers.map(header => {
                let value = row[header];
                
                // 处理特殊字符
                if (typeof value === 'string') {
                    value = value.replace(/"/g, '""'); // 转义双引号
                    if (value.includes(',') || value.includes('\n') || value.includes('"')) {
                        value = `"${value}"`; // 包含特殊字符时用双引号包裹
                    }
                }
                
                return value !== null && value !== undefined ? value : '';
            }).join(',')
        );

        // 添加 BOM 以支持 Excel 正确显示中文
        const bom = '\uFEFF';
        return bom + [headers.join(','), ...rows].join('\n');
    },

    /**
     * 下载文件
     */
    downloadFile(content, filename, mimeType) {
        const blob = new Blob([content], { type: mimeType });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        
        console.log(`✓ 文件已导出: ${filename}`);
    },

    /**
     * 导出 ECharts 图表为图片
     */
    exportChartImage(chart, filename, type = 'png') {
        if (!chart || !chart.getDataURL) {
            console.error('无效的图表对象');
            return;
        }

        try {
            const url = chart.getDataURL({
                type: type,
                pixelRatio: 2, // 提高清晰度
                backgroundColor: '#fff'
            });

            const a = document.createElement('a');
            a.href = url;
            a.download = filename || `chart-${Date.now()}.${type}`;
            a.click();

            console.log(`✓ 图表已导出: ${a.download}`);
        } catch (error) {
            console.error('导出图表失败:', error);
        }
    },

    /**
     * 导出 DOM 元素为图片（使用 html2canvas）
     */
    async exportElementImage(element, filename) {
        if (typeof html2canvas === 'undefined') {
            console.error('html2canvas 库未加载');
            return;
        }

        try {
            const canvas = await html2canvas(element, {
                backgroundColor: '#1a1a1a',
                scale: 2
            });

            canvas.toBlob(blob => {
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = filename || `screenshot-${Date.now()}.png`;
                a.click();
                URL.revokeObjectURL(url);

                console.log(`✓ 截图已导出: ${a.download}`);
            });
        } catch (error) {
            console.error('导出截图失败:', error);
        }
    },

    /**
     * 导出为 Excel（使用 SheetJS）
     */
    exportExcel(data, filename, sheetName = 'Sheet1') {
        if (typeof XLSX === 'undefined') {
            console.error('SheetJS 库未加载，降级为 CSV 导出');
            this.exportCSV(data, filename.replace('.xlsx', '.csv'));
            return;
        }

        try {
            const wb = XLSX.utils.book_new();
            const ws = XLSX.utils.json_to_sheet(data);
            XLSX.utils.book_append_sheet(wb, ws, sheetName);
            XLSX.writeFile(wb, filename || `export-${Date.now()}.xlsx`);

            console.log(`✓ Excel 已导出: ${filename}`);
        } catch (error) {
            console.error('导出 Excel 失败:', error);
        }
    },

    /**
     * 生成 PDF 报告（使用 jsPDF）
     */
    async exportPDF(title, components, filename) {
        if (typeof jspdf === 'undefined') {
            console.error('jsPDF 库未加载');
            return;
        }

        try {
            const { jsPDF } = jspdf;
            const doc = new jsPDF('p', 'mm', 'a4');
            
            let yOffset = 20;
            
            // 添加标题
            doc.setFontSize(20);
            doc.text(title, 105, yOffset, { align: 'center' });
            yOffset += 15;
            
            // 添加日期
            doc.setFontSize(10);
            doc.text(`生成时间: ${new Date().toLocaleString('zh-CN')}`, 105, yOffset, { align: 'center' });
            yOffset += 15;
            
            // 添加组件截图
            for (const component of components) {
                if (yOffset > 250) {
                    doc.addPage();
                    yOffset = 20;
                }
                
                // 添加组件标题
                doc.setFontSize(14);
                doc.text(component.title, 20, yOffset);
                yOffset += 10;
                
                // 添加组件截图（如果有）
                if (component.element) {
                    const canvas = await html2canvas(component.element, {
                        backgroundColor: '#fff',
                        scale: 1
                    });
                    const imgData = canvas.toDataURL('image/jpeg', 0.8);
                    const imgWidth = 170;
                    const imgHeight = (canvas.height * imgWidth) / canvas.width;
                    
                    if (yOffset + imgHeight > 280) {
                        doc.addPage();
                        yOffset = 20;
                    }
                    
                    doc.addImage(imgData, 'JPEG', 20, yOffset, imgWidth, imgHeight);
                    yOffset += imgHeight + 10;
                }
            }
            
            doc.save(filename || `report-${Date.now()}.pdf`);
            console.log(`✓ PDF 报告已生成: ${filename}`);
        } catch (error) {
            console.error('生成 PDF 失败:', error);
        }
    },

    /**
     * 复制到剪贴板
     */
    copyToClipboard(text) {
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(() => {
                console.log('✓ 已复制到剪贴板');
            }).catch(err => {
                console.error('复制失败:', err);
                this.fallbackCopy(text);
            });
        } else {
            this.fallbackCopy(text);
        }
    },

    /**
     * 降级复制方法
     */
    fallbackCopy(text) {
        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        
        try {
            document.execCommand('copy');
            console.log('✓ 已复制到剪贴板（降级方法）');
        } catch (err) {
            console.error('复制失败:', err);
        }
        
        document.body.removeChild(textarea);
    },

    /**
     * 分享数据（使用 Web Share API）
     */
    async shareData(data) {
        if (!navigator.share) {
            console.warn('当前浏览器不支持 Web Share API');
            return false;
        }

        try {
            await navigator.share(data);
            console.log('✓ 分享成功');
            return true;
        } catch (error) {
            if (error.name !== 'AbortError') {
                console.error('分享失败:', error);
            }
            return false;
        }
    },

    /**
     * 打印页面
     */
    print() {
        window.print();
    },

    /**
     * 导出多个数据集为 ZIP（需要 JSZip）
     */
    async exportZip(files, zipFilename) {
        if (typeof JSZip === 'undefined') {
            console.error('JSZip 库未加载');
            return;
        }

        try {
            const zip = new JSZip();
            
            files.forEach(file => {
                zip.file(file.name, file.content);
            });
            
            const blob = await zip.generateAsync({ type: 'blob' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = zipFilename || `export-${Date.now()}.zip`;
            a.click();
            URL.revokeObjectURL(url);
            
            console.log(`✓ ZIP 已导出: ${a.download}`);
        } catch (error) {
            console.error('导出 ZIP 失败:', error);
        }
    }
};

// 导出为全局对象
window.ExportUtils = ExportUtils;


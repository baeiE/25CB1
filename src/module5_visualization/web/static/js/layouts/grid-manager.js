/**
 * GridStack 布局管理器
 * 管理仪表盘的网格布局、组件添加/删除、布局切换等
 */

class GridManager {
    constructor(containerId, config = {}) {
        this.containerId = containerId;
        this.config = {
            column: config.column || 12,
            cellHeight: config.cellHeight || 50,
            margin: config.margin || 10,
            float: config.float || false,
            removable: config.removable || false,
            ...config
        };
        
        this.grid = null;
        this.components = new Map(); // 存储组件实例
        this.currentLayout = 'trading';
        
        this.init();
    }

    /**
     * 初始化 GridStack
     */
    init() {
        try {
            this.grid = GridStack.init(this.config, `#${this.containerId}`);
            console.log('✓ GridStack 初始化成功');
            
            // 监听布局变化
            this.grid.on('change', (event, items) => {
                this.onLayoutChange(items);
            });
            
            // 监听组件移除
            this.grid.on('removed', (event, items) => {
                items.forEach(item => {
                    const component = this.components.get(item.id);
                    if (component && component.destroy) {
                        component.destroy();
                    }
                    this.components.delete(item.id);
                });
            });
            
            return true;
        } catch (error) {
            console.error('✗ GridStack 初始化失败:', error);
            return false;
        }
    }

    /**
     * 加载布局
     */
    loadLayout(layoutName) {
        console.log(`加载布局: ${layoutName}`);
        
        // 清除现有布局
        this.clear();
        
        // 获取布局配置
        let layout = getLayoutPreset(layoutName);
        
        // 如果是自定义布局，尝试从 localStorage 加载
        if (!layout) {
            layout = loadCustomLayout(layoutName);
        }
        
        if (!layout) {
            console.error(`布局 "${layoutName}" 不存在`);
            return false;
        }
        
        // 添加组件
        layout.forEach(item => {
            this.addComponent(item);
        });
        
        this.currentLayout = layoutName;
        console.log(`✓ 布局 "${layoutName}" 加载完成`);
        return true;
    }

    /**
     * 添加组件到网格
     */
    addComponent(config) {
        const { id, component, x, y, w, h, title, icon, ...options } = config;
        
        // 创建组件 HTML
        const componentHTML = this.createComponentHTML(id, title, icon);
        
        // 添加到网格
        const gridItem = this.grid.addWidget(componentHTML, {
            id: id,
            x: x,
            y: y,
            w: w,
            h: h,
            ...options
        });
        
        // 初始化组件实例
        try {
            const ComponentClass = window[component];
            if (ComponentClass && typeof ComponentClass === 'function') {
                const componentInstance = new ComponentClass(id, options);
                this.components.set(id, componentInstance);
                
                // 触发组件初始化
                if (componentInstance.init) {
                    componentInstance.init();
                }
            } else {
                console.warn(`组件类 "${component}" 未找到`);
            }
        } catch (error) {
            console.error(`初始化组件 "${component}" 失败:`, error);
        }
        
        return gridItem;
    }

    /**
     * 创建组件 HTML 结构
     */
    createComponentHTML(id, title, icon = '') {
        return `
            <div class="grid-stack-item" gs-id="${id}">
                <div class="grid-stack-item-content">
                    <div class="component-container">
                        <div class="component-header">
                            <h3 class="component-title">
                                <span class="component-icon">${icon}</span>
                                <span>${title}</span>
                            </h3>
                            <div class="component-actions">
                                <button class="component-btn refresh-btn" data-id="${id}" title="刷新">
                                    <span>🔄</span>
                                </button>
                                <button class="component-btn fullscreen-btn" data-id="${id}" title="全屏">
                                    <span>⛶</span>
                                </button>
                                <button class="component-btn close-btn" data-id="${id}" title="关闭">
                                    <span>✕</span>
                                </button>
                            </div>
                        </div>
                        <div class="component-body" id="${id}-body">
                            <!-- 组件内容将由组件类填充 -->
                        </div>
                    </div>
                </div>
            </div>
        `;
    }

    /**
     * 移除组件
     */
    removeComponent(id) {
        const el = document.querySelector(`[gs-id="${id}"]`);
        if (el) {
            this.grid.removeWidget(el);
        }
    }

    /**
     * 获取组件实例
     */
    getComponent(id) {
        return this.components.get(id);
    }

    /**
     * 获取所有组件
     */
    getAllComponents() {
        return Array.from(this.components.values());
    }

    /**
     * 清除所有组件
     */
    clear() {
        this.grid.removeAll();
        this.components.clear();
    }

    /**
     * 获取当前布局配置
     */
    getCurrentLayout() {
        const serialized = this.grid.save();
        return serialized.map(item => {
            const component = this.components.get(item.id);
            return {
                id: item.id,
                component: component ? component.constructor.name : 'Unknown',
                x: item.x,
                y: item.y,
                w: item.w,
                h: item.h,
                title: item.title || '',
                icon: item.icon || ''
            };
        });
    }

    /**
     * 保存当前布局
     */
    saveCurrentLayout(name) {
        const layout = this.getCurrentLayout();
        return saveCustomLayout(name, layout);
    }

    /**
     * 启用/禁用拖拽
     */
    setDraggable(enabled) {
        if (enabled) {
            this.grid.enableMove(true);
        } else {
            this.grid.disableMove(true);
        }
    }

    /**
     * 启用/禁用调整大小
     */
    setResizable(enabled) {
        if (enabled) {
            this.grid.enableResize(true);
        } else {
            this.grid.disableResize(true);
        }
    }

    /**
     * 布局变化回调
     */
    onLayoutChange(items) {
        console.log('布局已变化', items);
        
        // 通知所有组件调整大小
        items.forEach(item => {
            const component = this.components.get(item.id);
            if (component && component.onResize) {
                component.onResize();
            }
        });
        
        // 触发自定义事件
        $(document).trigger('layout:changed', [items]);
    }

    /**
     * 刷新所有组件
     */
    refreshAll() {
        this.components.forEach(component => {
            if (component.refresh) {
                component.refresh();
            }
        });
    }

    /**
     * 销毁
     */
    destroy() {
        if (this.grid) {
            this.grid.destroy();
        }
        this.components.clear();
    }
}

/**
 * 绑定组件操作按钮事件
 */
function bindComponentActions(gridManager) {
    // 刷新按钮
    $(document).on('click', '.refresh-btn', function() {
        const id = $(this).data('id');
        const component = gridManager.getComponent(id);
        if (component && component.refresh) {
            component.refresh();
        }
    });

    // 全屏按钮
    $(document).on('click', '.fullscreen-btn', function() {
        const id = $(this).data('id');
        const el = document.querySelector(`[gs-id="${id}"]`);
        if (el) {
            if (document.fullscreenElement) {
                document.exitFullscreen();
            } else {
                el.requestFullscreen();
            }
        }
    });

    // 关闭按钮
    $(document).on('click', '.close-btn', function() {
        const id = $(this).data('id');
        if (confirm(`确定要关闭 "${id}" 组件吗？`)) {
            gridManager.removeComponent(id);
        }
    });

    // 监听全屏变化
    document.addEventListener('fullscreenchange', () => {
        if (!document.fullscreenElement) {
            // 退出全屏时调整所有组件大小
            gridManager.refreshAll();
        }
    });
}


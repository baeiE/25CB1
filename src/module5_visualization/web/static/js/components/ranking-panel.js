/**
 * 排行榜组件
 * 显示涨跌幅、成交额等排行
 */

class RankingPanel extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.rankingType = 'change'; // change, volume, amount
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div>
                <div class="ranking-tabs">
                    <button class="ranking-tab active" data-type="change">涨跌幅</button>
                    <button class="ranking-tab" data-type="volume">成交量</button>
                    <button class="ranking-tab" data-type="amount">成交额</button>
                </div>
                <table class="ranking-table">
                    <thead>
                        <tr>
                            <th>排名</th>
                            <th>标的</th>
                            <th>涨跌幅</th>
                            <th>成交量</th>
                        </tr>
                    </thead>
                    <tbody id="${this.id}-tbody"></tbody>
                </table>
            </div>
        `;
        
        $('.ranking-tab').on('click', (e) => {
            const $btn = $(e.currentTarget);
            $btn.addClass('active').siblings().removeClass('active');
            this.rankingType = $btn.data('type');
            this.refresh();
        });
    }

    async loadData() {
        const date = this.getCurrentDate();
        if (!date) return null;
        
        // 这里简化实现，实际应该从API获取排行数据
        return [
            { symbol: '113697.SH', change: 5.23, volume: 1234567 },
            { symbol: '128130.SZ', change: 3.45, volume: 987654 },
            { symbol: '600000.SH', change: 2.10, volume: 654321 }
        ];
    }

    update(data) {
        if (!data) return;
        
        const tbody = $(`#${this.id}-tbody`);
        tbody.empty();
        
        data.forEach((item, index) => {
            const html = `
                <tr data-symbol="${item.symbol}">
                    <td class="rank-number rank-${index + 1}">${index + 1}</td>
                    <td>${item.symbol}</td>
                    <td class="${item.change >= 0 ? 'text-danger' : 'text-success'}">
                        ${item.change >= 0 ? '+' : ''}${item.change}%
                    </td>
                    <td>${item.volume}</td>
                </tr>
            `;
            tbody.append(html);
        });
        
        // 点击跳转
        $('.ranking-table tr[data-symbol]').on('click', function() {
            const symbol = $(this).data('symbol');
            $('#symbolSelect').val(symbol).trigger('change');
        });
    }
}

// 注册组件
ComponentRegistry.register('RankingPanel', RankingPanel);


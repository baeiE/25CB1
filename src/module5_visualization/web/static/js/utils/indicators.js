/**
 * 技术指标计算工具
 * 提供常用技术指标的计算方法
 */

const Indicators = {
    /**
     * 计算简单移动平均线 (SMA)
     * @param {Array} data - 数据数组
     * @param {Number} period - 周期
     * @param {String} field - 字段名（默认 'close'）
     * @returns {Array}
     */
    SMA(data, period, field = 'close') {
        const result = [];
        for (let i = 0; i < data.length; i++) {
            if (i < period - 1) {
                result.push(null);
            } else {
                let sum = 0;
                for (let j = 0; j < period; j++) {
                    sum += data[i - j][field];
                }
                result.push(sum / period);
            }
        }
        return result;
    },

    /**
     * 计算指数移动平均线 (EMA)
     * @param {Array} data - 数据数组
     * @param {Number} period - 周期
     * @param {String} field - 字段名
     * @returns {Array}
     */
    EMA(data, period, field = 'close') {
        const result = [];
        const multiplier = 2 / (period + 1);
        
        // 第一个 EMA 使用 SMA
        let ema = 0;
        for (let i = 0; i < period; i++) {
            ema += data[i][field];
        }
        ema = ema / period;
        result.push(ema);
        
        // 后续使用 EMA 公式
        for (let i = period; i < data.length; i++) {
            ema = (data[i][field] - ema) * multiplier + ema;
            result.push(ema);
        }
        
        // 前面的数据填充 null
        for (let i = 0; i < period - 1; i++) {
            result.unshift(null);
        }
        
        return result;
    },

    /**
     * 计算 MACD
     * @param {Array} data - 数据数组
     * @param {Number} fastPeriod - 快线周期（默认12）
     * @param {Number} slowPeriod - 慢线周期（默认26）
     * @param {Number} signalPeriod - 信号线周期（默认9）
     * @returns {Object} { dif, dea, macd }
     */
    MACD(data, fastPeriod = 12, slowPeriod = 26, signalPeriod = 9) {
        const emaFast = this.EMA(data, fastPeriod);
        const emaSlow = this.EMA(data, slowPeriod);
        
        // DIF = EMA(12) - EMA(26)
        const dif = emaFast.map((fast, i) => {
            if (fast === null || emaSlow[i] === null) return null;
            return fast - emaSlow[i];
        });
        
        // DEA = EMA(DIF, 9)
        const difData = dif.map(val => ({ close: val || 0 }));
        const dea = this.EMA(difData, signalPeriod);
        
        // MACD = 2 * (DIF - DEA)
        const macd = dif.map((difVal, i) => {
            if (difVal === null || dea[i] === null) return null;
            return 2 * (difVal - dea[i]);
        });
        
        return { dif, dea, macd };
    },

    /**
     * 计算 RSI (相对强弱指标)
     * @param {Array} data - 数据数组
     * @param {Number} period - 周期（默认14）
     * @returns {Array}
     */
    RSI(data, period = 14) {
        const result = [];
        const gains = [];
        const losses = [];
        
        // 计算涨跌
        for (let i = 1; i < data.length; i++) {
            const change = data[i].close - data[i - 1].close;
            gains.push(change > 0 ? change : 0);
            losses.push(change < 0 ? Math.abs(change) : 0);
        }
        
        // 计算 RSI
        for (let i = 0; i < gains.length; i++) {
            if (i < period - 1) {
                result.push(null);
            } else {
                let avgGain = 0;
                let avgLoss = 0;
                for (let j = 0; j < period; j++) {
                    avgGain += gains[i - j];
                    avgLoss += losses[i - j];
                }
                avgGain /= period;
                avgLoss /= period;
                
                const rs = avgLoss === 0 ? 100 : avgGain / avgLoss;
                const rsi = 100 - (100 / (1 + rs));
                result.push(rsi);
            }
        }
        
        // 第一个数据点填充 null
        result.unshift(null);
        
        return result;
    },

    /**
     * 计算布林带 (Bollinger Bands)
     * @param {Array} data - 数据数组
     * @param {Number} period - 周期（默认20）
     * @param {Number} stdDev - 标准差倍数（默认2）
     * @returns {Object} { upper, middle, lower }
     */
    BOLL(data, period = 20, stdDev = 2) {
        const middle = this.SMA(data, period);
        const upper = [];
        const lower = [];
        
        for (let i = 0; i < data.length; i++) {
            if (i < period - 1) {
                upper.push(null);
                lower.push(null);
            } else {
                // 计算标准差
                let sum = 0;
                for (let j = 0; j < period; j++) {
                    sum += Math.pow(data[i - j].close - middle[i], 2);
                }
                const std = Math.sqrt(sum / period);
                
                upper.push(middle[i] + stdDev * std);
                lower.push(middle[i] - stdDev * std);
            }
        }
        
        return { upper, middle, lower };
    },

    /**
     * 计算 KDJ
     * @param {Array} data - 数据数组
     * @param {Number} period - 周期（默认9）
     * @returns {Object} { k, d, j }
     */
    KDJ(data, period = 9) {
        const k = [];
        const d = [];
        const j = [];
        
        let prevK = 50;
        let prevD = 50;
        
        for (let i = 0; i < data.length; i++) {
            if (i < period - 1) {
                k.push(null);
                d.push(null);
                j.push(null);
            } else {
                // 找到周期内的最高价和最低价
                let highest = data[i].high;
                let lowest = data[i].low;
                for (let j = 0; j < period; j++) {
                    const idx = i - j;
                    if (data[idx].high > highest) highest = data[idx].high;
                    if (data[idx].low < lowest) lowest = data[idx].low;
                }
                
                // RSV = (收盘价 - 最低价) / (最高价 - 最低价) * 100
                const rsv = (highest === lowest) ? 0 : 
                    (data[i].close - lowest) / (highest - lowest) * 100;
                
                // K = 2/3 * 前K + 1/3 * RSV
                const currentK = (2 / 3) * prevK + (1 / 3) * rsv;
                k.push(currentK);
                
                // D = 2/3 * 前D + 1/3 * K
                const currentD = (2 / 3) * prevD + (1 / 3) * currentK;
                d.push(currentD);
                
                // J = 3 * K - 2 * D
                const currentJ = 3 * currentK - 2 * currentD;
                j.push(currentJ);
                
                prevK = currentK;
                prevD = currentD;
            }
        }
        
        return { k, d, j };
    },

    /**
     * 计算 ATR (平均真实波幅)
     * @param {Array} data - 数据数组
     * @param {Number} period - 周期（默认14）
     * @returns {Array}
     */
    ATR(data, period = 14) {
        const tr = [];
        const atr = [];
        
        // 计算 TR (真实波幅)
        for (let i = 0; i < data.length; i++) {
            if (i === 0) {
                tr.push(data[i].high - data[i].low);
            } else {
                const hl = data[i].high - data[i].low;
                const hc = Math.abs(data[i].high - data[i - 1].close);
                const lc = Math.abs(data[i].low - data[i - 1].close);
                tr.push(Math.max(hl, hc, lc));
            }
        }
        
        // 计算 ATR (TR 的移动平均)
        for (let i = 0; i < tr.length; i++) {
            if (i < period - 1) {
                atr.push(null);
            } else if (i === period - 1) {
                // 第一个 ATR 是 TR 的简单平均
                let sum = 0;
                for (let j = 0; j < period; j++) {
                    sum += tr[i - j];
                }
                atr.push(sum / period);
            } else {
                // 后续 ATR = (前 ATR * (period - 1) + 当前 TR) / period
                const prevATR = atr[i - 1];
                atr.push((prevATR * (period - 1) + tr[i]) / period);
            }
        }
        
        return atr;
    },

    /**
     * 检测金叉/死叉
     * @param {Array} fast - 快线数据
     * @param {Array} slow - 慢线数据
     * @returns {Array} 返回信号数组，1=金叉，-1=死叉，0=无信号
     */
    detectCross(fast, slow) {
        const signals = [];
        
        for (let i = 0; i < fast.length; i++) {
            if (i === 0 || fast[i] === null || slow[i] === null ||
                fast[i - 1] === null || slow[i - 1] === null) {
                signals.push(0);
            } else {
                // 金叉：快线从下方穿越慢线
                if (fast[i - 1] <= slow[i - 1] && fast[i] > slow[i]) {
                    signals.push(1);
                }
                // 死叉：快线从上方穿越慢线
                else if (fast[i - 1] >= slow[i - 1] && fast[i] < slow[i]) {
                    signals.push(-1);
                } else {
                    signals.push(0);
                }
            }
        }
        
        return signals;
    },

    /**
     * 检测背离
     * @param {Array} priceData - 价格数据
     * @param {Array} indicatorData - 指标数据
     * @param {Number} lookback - 回看周期
     * @returns {Array} 返回背离信号，1=顶背离，-1=底背离，0=无
     */
    detectDivergence(priceData, indicatorData, lookback = 5) {
        const signals = [];
        
        for (let i = 0; i < priceData.length; i++) {
            if (i < lookback * 2) {
                signals.push(0);
                continue;
            }
            
            // 检查是否形成两个峰/谷
            const pricePeaks = this.findPeaks(priceData.slice(i - lookback * 2, i + 1));
            const indicatorPeaks = this.findPeaks(indicatorData.slice(i - lookback * 2, i + 1));
            
            // 顶背离：价格创新高，指标未创新高
            if (pricePeaks.length >= 2 && indicatorPeaks.length >= 2) {
                const lastPriceIdx = pricePeaks[pricePeaks.length - 1];
                const prevPriceIdx = pricePeaks[pricePeaks.length - 2];
                const lastIndIdx = indicatorPeaks[indicatorPeaks.length - 1];
                const prevIndIdx = indicatorPeaks[indicatorPeaks.length - 2];
                
                const priceHigh = priceData[i - lookback * 2 + lastPriceIdx] > 
                    priceData[i - lookback * 2 + prevPriceIdx];
                const indHigh = indicatorData[i - lookback * 2 + lastIndIdx] < 
                    indicatorData[i - lookback * 2 + prevIndIdx];
                
                if (priceHigh && indHigh) {
                    signals.push(1); // 顶背离
                    continue;
                }
            }
            
            // 底背离：价格创新低，指标未创新低
            const priceTroughs = this.findTroughs(priceData.slice(i - lookback * 2, i + 1));
            const indicatorTroughs = this.findTroughs(indicatorData.slice(i - lookback * 2, i + 1));
            
            if (priceTroughs.length >= 2 && indicatorTroughs.length >= 2) {
                const lastPriceIdx = priceTroughs[priceTroughs.length - 1];
                const prevPriceIdx = priceTroughs[priceTroughs.length - 2];
                const lastIndIdx = indicatorTroughs[indicatorTroughs.length - 1];
                const prevIndIdx = indicatorTroughs[indicatorTroughs.length - 2];
                
                const priceLow = priceData[i - lookback * 2 + lastPriceIdx] < 
                    priceData[i - lookback * 2 + prevPriceIdx];
                const indLow = indicatorData[i - lookback * 2 + lastIndIdx] > 
                    indicatorData[i - lookback * 2 + prevIndIdx];
                
                if (priceLow && indLow) {
                    signals.push(-1); // 底背离
                    continue;
                }
            }
            
            signals.push(0);
        }
        
        return signals;
    },

    /**
     * 找峰值
     */
    findPeaks(data) {
        const peaks = [];
        for (let i = 1; i < data.length - 1; i++) {
            if (data[i] > data[i - 1] && data[i] > data[i + 1]) {
                peaks.push(i);
            }
        }
        return peaks;
    },

    /**
     * 找谷值
     */
    findTroughs(data) {
        const troughs = [];
        for (let i = 1; i < data.length - 1; i++) {
            if (data[i] < data[i - 1] && data[i] < data[i + 1]) {
                troughs.push(i);
            }
        }
        return troughs;
    }
};


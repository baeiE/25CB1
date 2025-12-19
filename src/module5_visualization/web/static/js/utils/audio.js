/**
 * 音频提示工具
 * 用于预警系统的声音提示
 */

class AudioManager {
    constructor() {
        this.sounds = {};
        this.enabled = true;
        this.volume = 0.7;
        
        // 预加载音效
        this.preloadSounds();
    }

    /**
     * 预加载音效文件
     */
    preloadSounds() {
        // 使用 Web Audio API 生成音效（避免依赖外部文件）
        const audioContext = new (window.AudioContext || window.webkitAudioContext)();
        
        // 提示音
        this.sounds.beep = this.createBeepSound(audioContext, 800, 0.1);
        
        // 警告音
        this.sounds.warning = this.createBeepSound(audioContext, 600, 0.2);
        
        // 错误音
        this.sounds.error = this.createBeepSound(audioContext, 400, 0.3);
        
        // 成功音
        this.sounds.success = this.createBeepSound(audioContext, 1000, 0.15);
        
        console.log('✓ 音效已预加载');
    }

    /**
     * 创建蜂鸣音
     */
    createBeepSound(audioContext, frequency, duration) {
        return () => {
            if (!this.enabled) return;
            
            const oscillator = audioContext.createOscillator();
            const gainNode = audioContext.createGain();
            
            oscillator.connect(gainNode);
            gainNode.connect(audioContext.destination);
            
            oscillator.frequency.value = frequency;
            oscillator.type = 'sine';
            
            gainNode.gain.setValueAtTime(this.volume, audioContext.currentTime);
            gainNode.gain.exponentialRampToValueAtTime(
                0.01, 
                audioContext.currentTime + duration
            );
            
            oscillator.start(audioContext.currentTime);
            oscillator.stop(audioContext.currentTime + duration);
        };
    }

    /**
     * 播放音效
     */
    play(soundName) {
        if (!this.enabled) {
            return;
        }
        
        if (this.sounds[soundName]) {
            this.sounds[soundName]();
        } else {
            console.warn(`音效 "${soundName}" 不存在`);
        }
    }

    /**
     * 播放提示音
     */
    playBeep() {
        this.play('beep');
    }

    /**
     * 播放警告音
     */
    playWarning() {
        this.play('warning');
    }

    /**
     * 播放错误音
     */
    playError() {
        this.play('error');
    }

    /**
     * 播放成功音
     */
    playSuccess() {
        this.play('success');
    }

    /**
     * 启用/禁用音效
     */
    setEnabled(enabled) {
        this.enabled = enabled;
        localStorage.setItem('audioEnabled', enabled);
        console.log(`音效已${enabled ? '启用' : '禁用'}`);
    }

    /**
     * 设置音量
     */
    setVolume(volume) {
        this.volume = Math.max(0, Math.min(1, volume));
        localStorage.setItem('audioVolume', this.volume);
    }

    /**
     * 从 LocalStorage 加载设置
     */
    loadSettings() {
        const enabled = localStorage.getItem('audioEnabled');
        if (enabled !== null) {
            this.enabled = enabled === 'true';
        }
        
        const volume = localStorage.getItem('audioVolume');
        if (volume !== null) {
            this.volume = parseFloat(volume);
        }
    }
}

// 全局音频管理器实例
window.audioManager = new AudioManager();
window.audioManager.loadSettings();

/**
 * 语音合成（可选）
 */
class SpeechManager {
    constructor() {
        this.enabled = false;
        this.synth = window.speechSynthesis;
        this.voice = null;
        
        if (this.synth) {
            this.loadVoices();
        }
    }

    /**
     * 加载可用语音
     */
    loadVoices() {
        const voices = this.synth.getVoices();
        // 优先使用中文语音
        this.voice = voices.find(v => v.lang === 'zh-CN') || voices[0];
        
        if (voices.length === 0) {
            // 某些浏览器需要延迟加载
            this.synth.onvoiceschanged = () => {
                const voices = this.synth.getVoices();
                this.voice = voices.find(v => v.lang === 'zh-CN') || voices[0];
            };
        }
    }

    /**
     * 朗读文本
     */
    speak(text) {
        if (!this.enabled || !this.synth) {
            return;
        }
        
        // 取消当前朗读
        this.synth.cancel();
        
        const utterance = new SpeechSynthesisUtterance(text);
        if (this.voice) {
            utterance.voice = this.voice;
        }
        utterance.rate = 1.2; // 语速
        utterance.pitch = 1; // 音调
        utterance.volume = 0.8; // 音量
        
        this.synth.speak(utterance);
    }

    /**
     * 启用/禁用语音
     */
    setEnabled(enabled) {
        this.enabled = enabled;
        localStorage.setItem('speechEnabled', enabled);
        
        if (!enabled) {
            this.synth.cancel();
        }
    }

    /**
     * 停止朗读
     */
    stop() {
        if (this.synth) {
            this.synth.cancel();
        }
    }
}

// 全局语音管理器实例
window.speechManager = new SpeechManager();


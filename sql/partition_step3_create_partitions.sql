-- ============================================================================
-- 分区表迁移 - 步骤3: 创建所有分区
-- ============================================================================
-- 自动生成时间: 2025-11-15 12:33:24
-- 分区日期范围: 2025-08-17 至 2025-12-15
-- 总分区数: 120
-- ============================================================================

\echo '=========================================================================='
\echo '分区表迁移 - 步骤3: 创建所有分区'
\echo '=========================================================================='
\echo ''

-- 分区 1: 2025-08-17
\echo '创建分区: factor_values_20250817...'
CREATE TABLE IF NOT EXISTS factor_values_20250817 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-17 00:00:00') TO ('2025-08-18 00:00:00');

-- 分区 2: 2025-08-18
\echo '创建分区: factor_values_20250818...'
CREATE TABLE IF NOT EXISTS factor_values_20250818 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-18 00:00:00') TO ('2025-08-19 00:00:00');

-- 分区 3: 2025-08-19
\echo '创建分区: factor_values_20250819...'
CREATE TABLE IF NOT EXISTS factor_values_20250819 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-19 00:00:00') TO ('2025-08-20 00:00:00');

-- 分区 4: 2025-08-20
\echo '创建分区: factor_values_20250820...'
CREATE TABLE IF NOT EXISTS factor_values_20250820 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-20 00:00:00') TO ('2025-08-21 00:00:00');

-- 分区 5: 2025-08-21
\echo '创建分区: factor_values_20250821...'
CREATE TABLE IF NOT EXISTS factor_values_20250821 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-21 00:00:00') TO ('2025-08-22 00:00:00');

-- 分区 6: 2025-08-22
\echo '创建分区: factor_values_20250822...'
CREATE TABLE IF NOT EXISTS factor_values_20250822 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-22 00:00:00') TO ('2025-08-23 00:00:00');

-- 分区 7: 2025-08-23
\echo '创建分区: factor_values_20250823...'
CREATE TABLE IF NOT EXISTS factor_values_20250823 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-23 00:00:00') TO ('2025-08-24 00:00:00');

-- 分区 8: 2025-08-24
\echo '创建分区: factor_values_20250824...'
CREATE TABLE IF NOT EXISTS factor_values_20250824 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-24 00:00:00') TO ('2025-08-25 00:00:00');

-- 分区 9: 2025-08-25
\echo '创建分区: factor_values_20250825...'
CREATE TABLE IF NOT EXISTS factor_values_20250825 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-25 00:00:00') TO ('2025-08-26 00:00:00');

-- 分区 10: 2025-08-26
\echo '创建分区: factor_values_20250826...'
CREATE TABLE IF NOT EXISTS factor_values_20250826 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-26 00:00:00') TO ('2025-08-27 00:00:00');

-- 分区 11: 2025-08-27
\echo '创建分区: factor_values_20250827...'
CREATE TABLE IF NOT EXISTS factor_values_20250827 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-27 00:00:00') TO ('2025-08-28 00:00:00');

-- 分区 12: 2025-08-28
\echo '创建分区: factor_values_20250828...'
CREATE TABLE IF NOT EXISTS factor_values_20250828 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-28 00:00:00') TO ('2025-08-29 00:00:00');

-- 分区 13: 2025-08-29
\echo '创建分区: factor_values_20250829...'
CREATE TABLE IF NOT EXISTS factor_values_20250829 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-29 00:00:00') TO ('2025-08-30 00:00:00');

-- 分区 14: 2025-08-30
\echo '创建分区: factor_values_20250830...'
CREATE TABLE IF NOT EXISTS factor_values_20250830 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-30 00:00:00') TO ('2025-08-31 00:00:00');

-- 分区 15: 2025-08-31
\echo '创建分区: factor_values_20250831...'
CREATE TABLE IF NOT EXISTS factor_values_20250831 PARTITION OF factor_values
    FOR VALUES FROM ('2025-08-31 00:00:00') TO ('2025-09-01 00:00:00');

-- 分区 16: 2025-09-01
\echo '创建分区: factor_values_20250901...'
CREATE TABLE IF NOT EXISTS factor_values_20250901 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-01 00:00:00') TO ('2025-09-02 00:00:00');

-- 分区 17: 2025-09-02
\echo '创建分区: factor_values_20250902...'
CREATE TABLE IF NOT EXISTS factor_values_20250902 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-02 00:00:00') TO ('2025-09-03 00:00:00');

-- 分区 18: 2025-09-03
\echo '创建分区: factor_values_20250903...'
CREATE TABLE IF NOT EXISTS factor_values_20250903 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-03 00:00:00') TO ('2025-09-04 00:00:00');

-- 分区 19: 2025-09-04
\echo '创建分区: factor_values_20250904...'
CREATE TABLE IF NOT EXISTS factor_values_20250904 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-04 00:00:00') TO ('2025-09-05 00:00:00');

-- 分区 20: 2025-09-05
\echo '创建分区: factor_values_20250905...'
CREATE TABLE IF NOT EXISTS factor_values_20250905 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-05 00:00:00') TO ('2025-09-06 00:00:00');

-- 分区 21: 2025-09-06
\echo '创建分区: factor_values_20250906...'
CREATE TABLE IF NOT EXISTS factor_values_20250906 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-06 00:00:00') TO ('2025-09-07 00:00:00');

-- 分区 22: 2025-09-07
\echo '创建分区: factor_values_20250907...'
CREATE TABLE IF NOT EXISTS factor_values_20250907 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-07 00:00:00') TO ('2025-09-08 00:00:00');

-- 分区 23: 2025-09-08
\echo '创建分区: factor_values_20250908...'
CREATE TABLE IF NOT EXISTS factor_values_20250908 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-08 00:00:00') TO ('2025-09-09 00:00:00');

-- 分区 24: 2025-09-09
\echo '创建分区: factor_values_20250909...'
CREATE TABLE IF NOT EXISTS factor_values_20250909 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-09 00:00:00') TO ('2025-09-10 00:00:00');

-- 分区 25: 2025-09-10
\echo '创建分区: factor_values_20250910...'
CREATE TABLE IF NOT EXISTS factor_values_20250910 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-10 00:00:00') TO ('2025-09-11 00:00:00');

-- 分区 26: 2025-09-11
\echo '创建分区: factor_values_20250911...'
CREATE TABLE IF NOT EXISTS factor_values_20250911 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-11 00:00:00') TO ('2025-09-12 00:00:00');

-- 分区 27: 2025-09-12
\echo '创建分区: factor_values_20250912...'
CREATE TABLE IF NOT EXISTS factor_values_20250912 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-12 00:00:00') TO ('2025-09-13 00:00:00');

-- 分区 28: 2025-09-13
\echo '创建分区: factor_values_20250913...'
CREATE TABLE IF NOT EXISTS factor_values_20250913 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-13 00:00:00') TO ('2025-09-14 00:00:00');

-- 分区 29: 2025-09-14
\echo '创建分区: factor_values_20250914...'
CREATE TABLE IF NOT EXISTS factor_values_20250914 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-14 00:00:00') TO ('2025-09-15 00:00:00');

-- 分区 30: 2025-09-15
\echo '创建分区: factor_values_20250915...'
CREATE TABLE IF NOT EXISTS factor_values_20250915 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-15 00:00:00') TO ('2025-09-16 00:00:00');

-- 分区 31: 2025-09-16
\echo '创建分区: factor_values_20250916...'
CREATE TABLE IF NOT EXISTS factor_values_20250916 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-16 00:00:00') TO ('2025-09-17 00:00:00');

-- 分区 32: 2025-09-17
\echo '创建分区: factor_values_20250917...'
CREATE TABLE IF NOT EXISTS factor_values_20250917 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-17 00:00:00') TO ('2025-09-18 00:00:00');

-- 分区 33: 2025-09-18
\echo '创建分区: factor_values_20250918...'
CREATE TABLE IF NOT EXISTS factor_values_20250918 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-18 00:00:00') TO ('2025-09-19 00:00:00');

-- 分区 34: 2025-09-19
\echo '创建分区: factor_values_20250919...'
CREATE TABLE IF NOT EXISTS factor_values_20250919 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-19 00:00:00') TO ('2025-09-20 00:00:00');

-- 分区 35: 2025-09-20
\echo '创建分区: factor_values_20250920...'
CREATE TABLE IF NOT EXISTS factor_values_20250920 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-20 00:00:00') TO ('2025-09-21 00:00:00');

-- 分区 36: 2025-09-21
\echo '创建分区: factor_values_20250921...'
CREATE TABLE IF NOT EXISTS factor_values_20250921 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-21 00:00:00') TO ('2025-09-22 00:00:00');

-- 分区 37: 2025-09-22
\echo '创建分区: factor_values_20250922...'
CREATE TABLE IF NOT EXISTS factor_values_20250922 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-22 00:00:00') TO ('2025-09-23 00:00:00');

-- 分区 38: 2025-09-23
\echo '创建分区: factor_values_20250923...'
CREATE TABLE IF NOT EXISTS factor_values_20250923 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-23 00:00:00') TO ('2025-09-24 00:00:00');

-- 分区 39: 2025-09-24
\echo '创建分区: factor_values_20250924...'
CREATE TABLE IF NOT EXISTS factor_values_20250924 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-24 00:00:00') TO ('2025-09-25 00:00:00');

-- 分区 40: 2025-09-25
\echo '创建分区: factor_values_20250925...'
CREATE TABLE IF NOT EXISTS factor_values_20250925 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-25 00:00:00') TO ('2025-09-26 00:00:00');

-- 分区 41: 2025-09-26
\echo '创建分区: factor_values_20250926...'
CREATE TABLE IF NOT EXISTS factor_values_20250926 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-26 00:00:00') TO ('2025-09-27 00:00:00');

-- 分区 42: 2025-09-27
\echo '创建分区: factor_values_20250927...'
CREATE TABLE IF NOT EXISTS factor_values_20250927 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-27 00:00:00') TO ('2025-09-28 00:00:00');

-- 分区 43: 2025-09-28
\echo '创建分区: factor_values_20250928...'
CREATE TABLE IF NOT EXISTS factor_values_20250928 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-28 00:00:00') TO ('2025-09-29 00:00:00');

-- 分区 44: 2025-09-29
\echo '创建分区: factor_values_20250929...'
CREATE TABLE IF NOT EXISTS factor_values_20250929 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-29 00:00:00') TO ('2025-09-30 00:00:00');

-- 分区 45: 2025-09-30
\echo '创建分区: factor_values_20250930...'
CREATE TABLE IF NOT EXISTS factor_values_20250930 PARTITION OF factor_values
    FOR VALUES FROM ('2025-09-30 00:00:00') TO ('2025-10-01 00:00:00');

-- 分区 46: 2025-10-01
\echo '创建分区: factor_values_20251001...'
CREATE TABLE IF NOT EXISTS factor_values_20251001 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-01 00:00:00') TO ('2025-10-02 00:00:00');

-- 分区 47: 2025-10-02
\echo '创建分区: factor_values_20251002...'
CREATE TABLE IF NOT EXISTS factor_values_20251002 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-02 00:00:00') TO ('2025-10-03 00:00:00');

-- 分区 48: 2025-10-03
\echo '创建分区: factor_values_20251003...'
CREATE TABLE IF NOT EXISTS factor_values_20251003 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-03 00:00:00') TO ('2025-10-04 00:00:00');

-- 分区 49: 2025-10-04
\echo '创建分区: factor_values_20251004...'
CREATE TABLE IF NOT EXISTS factor_values_20251004 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-04 00:00:00') TO ('2025-10-05 00:00:00');

-- 分区 50: 2025-10-05
\echo '创建分区: factor_values_20251005...'
CREATE TABLE IF NOT EXISTS factor_values_20251005 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-05 00:00:00') TO ('2025-10-06 00:00:00');

-- 分区 51: 2025-10-06
\echo '创建分区: factor_values_20251006...'
CREATE TABLE IF NOT EXISTS factor_values_20251006 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-06 00:00:00') TO ('2025-10-07 00:00:00');

-- 分区 52: 2025-10-07
\echo '创建分区: factor_values_20251007...'
CREATE TABLE IF NOT EXISTS factor_values_20251007 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-07 00:00:00') TO ('2025-10-08 00:00:00');

-- 分区 53: 2025-10-08
\echo '创建分区: factor_values_20251008...'
CREATE TABLE IF NOT EXISTS factor_values_20251008 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-08 00:00:00') TO ('2025-10-09 00:00:00');

-- 分区 54: 2025-10-09
\echo '创建分区: factor_values_20251009...'
CREATE TABLE IF NOT EXISTS factor_values_20251009 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-09 00:00:00') TO ('2025-10-10 00:00:00');

-- 分区 55: 2025-10-10
\echo '创建分区: factor_values_20251010...'
CREATE TABLE IF NOT EXISTS factor_values_20251010 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-10 00:00:00') TO ('2025-10-11 00:00:00');

-- 分区 56: 2025-10-11
\echo '创建分区: factor_values_20251011...'
CREATE TABLE IF NOT EXISTS factor_values_20251011 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-11 00:00:00') TO ('2025-10-12 00:00:00');

-- 分区 57: 2025-10-12
\echo '创建分区: factor_values_20251012...'
CREATE TABLE IF NOT EXISTS factor_values_20251012 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-12 00:00:00') TO ('2025-10-13 00:00:00');

-- 分区 58: 2025-10-13
\echo '创建分区: factor_values_20251013...'
CREATE TABLE IF NOT EXISTS factor_values_20251013 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-13 00:00:00') TO ('2025-10-14 00:00:00');

-- 分区 59: 2025-10-14
\echo '创建分区: factor_values_20251014...'
CREATE TABLE IF NOT EXISTS factor_values_20251014 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-14 00:00:00') TO ('2025-10-15 00:00:00');

-- 分区 60: 2025-10-15
\echo '创建分区: factor_values_20251015...'
CREATE TABLE IF NOT EXISTS factor_values_20251015 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-15 00:00:00') TO ('2025-10-16 00:00:00');

-- 分区 61: 2025-10-16
\echo '创建分区: factor_values_20251016...'
CREATE TABLE IF NOT EXISTS factor_values_20251016 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-16 00:00:00') TO ('2025-10-17 00:00:00');

-- 分区 62: 2025-10-17
\echo '创建分区: factor_values_20251017...'
CREATE TABLE IF NOT EXISTS factor_values_20251017 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-17 00:00:00') TO ('2025-10-18 00:00:00');

-- 分区 63: 2025-10-18
\echo '创建分区: factor_values_20251018...'
CREATE TABLE IF NOT EXISTS factor_values_20251018 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-18 00:00:00') TO ('2025-10-19 00:00:00');

-- 分区 64: 2025-10-19
\echo '创建分区: factor_values_20251019...'
CREATE TABLE IF NOT EXISTS factor_values_20251019 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-19 00:00:00') TO ('2025-10-20 00:00:00');

-- 分区 65: 2025-10-20
\echo '创建分区: factor_values_20251020...'
CREATE TABLE IF NOT EXISTS factor_values_20251020 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-20 00:00:00') TO ('2025-10-21 00:00:00');

-- 分区 66: 2025-10-21
\echo '创建分区: factor_values_20251021...'
CREATE TABLE IF NOT EXISTS factor_values_20251021 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-21 00:00:00') TO ('2025-10-22 00:00:00');

-- 分区 67: 2025-10-22
\echo '创建分区: factor_values_20251022...'
CREATE TABLE IF NOT EXISTS factor_values_20251022 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-22 00:00:00') TO ('2025-10-23 00:00:00');

-- 分区 68: 2025-10-23
\echo '创建分区: factor_values_20251023...'
CREATE TABLE IF NOT EXISTS factor_values_20251023 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-23 00:00:00') TO ('2025-10-24 00:00:00');

-- 分区 69: 2025-10-24
\echo '创建分区: factor_values_20251024...'
CREATE TABLE IF NOT EXISTS factor_values_20251024 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-24 00:00:00') TO ('2025-10-25 00:00:00');

-- 分区 70: 2025-10-25
\echo '创建分区: factor_values_20251025...'
CREATE TABLE IF NOT EXISTS factor_values_20251025 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-25 00:00:00') TO ('2025-10-26 00:00:00');

-- 分区 71: 2025-10-26
\echo '创建分区: factor_values_20251026...'
CREATE TABLE IF NOT EXISTS factor_values_20251026 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-26 00:00:00') TO ('2025-10-27 00:00:00');

-- 分区 72: 2025-10-27
\echo '创建分区: factor_values_20251027...'
CREATE TABLE IF NOT EXISTS factor_values_20251027 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-27 00:00:00') TO ('2025-10-28 00:00:00');

-- 分区 73: 2025-10-28
\echo '创建分区: factor_values_20251028...'
CREATE TABLE IF NOT EXISTS factor_values_20251028 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-28 00:00:00') TO ('2025-10-29 00:00:00');

-- 分区 74: 2025-10-29
\echo '创建分区: factor_values_20251029...'
CREATE TABLE IF NOT EXISTS factor_values_20251029 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-29 00:00:00') TO ('2025-10-30 00:00:00');

-- 分区 75: 2025-10-30
\echo '创建分区: factor_values_20251030...'
CREATE TABLE IF NOT EXISTS factor_values_20251030 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-30 00:00:00') TO ('2025-10-31 00:00:00');

-- 分区 76: 2025-10-31
\echo '创建分区: factor_values_20251031...'
CREATE TABLE IF NOT EXISTS factor_values_20251031 PARTITION OF factor_values
    FOR VALUES FROM ('2025-10-31 00:00:00') TO ('2025-11-01 00:00:00');

-- 分区 77: 2025-11-01
\echo '创建分区: factor_values_20251101...'
CREATE TABLE IF NOT EXISTS factor_values_20251101 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-01 00:00:00') TO ('2025-11-02 00:00:00');

-- 分区 78: 2025-11-02
\echo '创建分区: factor_values_20251102...'
CREATE TABLE IF NOT EXISTS factor_values_20251102 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-02 00:00:00') TO ('2025-11-03 00:00:00');

-- 分区 79: 2025-11-03
\echo '创建分区: factor_values_20251103...'
CREATE TABLE IF NOT EXISTS factor_values_20251103 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-03 00:00:00') TO ('2025-11-04 00:00:00');

-- 分区 80: 2025-11-04
\echo '创建分区: factor_values_20251104...'
CREATE TABLE IF NOT EXISTS factor_values_20251104 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-04 00:00:00') TO ('2025-11-05 00:00:00');

-- 分区 81: 2025-11-05
\echo '创建分区: factor_values_20251105...'
CREATE TABLE IF NOT EXISTS factor_values_20251105 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-05 00:00:00') TO ('2025-11-06 00:00:00');

-- 分区 82: 2025-11-06
\echo '创建分区: factor_values_20251106...'
CREATE TABLE IF NOT EXISTS factor_values_20251106 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-06 00:00:00') TO ('2025-11-07 00:00:00');

-- 分区 83: 2025-11-07
\echo '创建分区: factor_values_20251107...'
CREATE TABLE IF NOT EXISTS factor_values_20251107 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-07 00:00:00') TO ('2025-11-08 00:00:00');

-- 分区 84: 2025-11-08
\echo '创建分区: factor_values_20251108...'
CREATE TABLE IF NOT EXISTS factor_values_20251108 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-08 00:00:00') TO ('2025-11-09 00:00:00');

-- 分区 85: 2025-11-09
\echo '创建分区: factor_values_20251109...'
CREATE TABLE IF NOT EXISTS factor_values_20251109 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-09 00:00:00') TO ('2025-11-10 00:00:00');

-- 分区 86: 2025-11-10
\echo '创建分区: factor_values_20251110...'
CREATE TABLE IF NOT EXISTS factor_values_20251110 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-10 00:00:00') TO ('2025-11-11 00:00:00');

-- 分区 87: 2025-11-11
\echo '创建分区: factor_values_20251111...'
CREATE TABLE IF NOT EXISTS factor_values_20251111 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-11 00:00:00') TO ('2025-11-12 00:00:00');

-- 分区 88: 2025-11-12
\echo '创建分区: factor_values_20251112...'
CREATE TABLE IF NOT EXISTS factor_values_20251112 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-12 00:00:00') TO ('2025-11-13 00:00:00');

-- 分区 89: 2025-11-13
\echo '创建分区: factor_values_20251113...'
CREATE TABLE IF NOT EXISTS factor_values_20251113 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-13 00:00:00') TO ('2025-11-14 00:00:00');

-- 分区 90: 2025-11-14
\echo '创建分区: factor_values_20251114...'
CREATE TABLE IF NOT EXISTS factor_values_20251114 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-14 00:00:00') TO ('2025-11-15 00:00:00');

-- 分区 91: 2025-11-15
\echo '创建分区: factor_values_20251115...'
CREATE TABLE IF NOT EXISTS factor_values_20251115 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-15 00:00:00') TO ('2025-11-16 00:00:00');

-- 分区 92: 2025-11-16
\echo '创建分区: factor_values_20251116...'
CREATE TABLE IF NOT EXISTS factor_values_20251116 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-16 00:00:00') TO ('2025-11-17 00:00:00');

-- 分区 93: 2025-11-17
\echo '创建分区: factor_values_20251117...'
CREATE TABLE IF NOT EXISTS factor_values_20251117 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-17 00:00:00') TO ('2025-11-18 00:00:00');

-- 分区 94: 2025-11-18
\echo '创建分区: factor_values_20251118...'
CREATE TABLE IF NOT EXISTS factor_values_20251118 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-18 00:00:00') TO ('2025-11-19 00:00:00');

-- 分区 95: 2025-11-19
\echo '创建分区: factor_values_20251119...'
CREATE TABLE IF NOT EXISTS factor_values_20251119 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-19 00:00:00') TO ('2025-11-20 00:00:00');

-- 分区 96: 2025-11-20
\echo '创建分区: factor_values_20251120...'
CREATE TABLE IF NOT EXISTS factor_values_20251120 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-20 00:00:00') TO ('2025-11-21 00:00:00');

-- 分区 97: 2025-11-21
\echo '创建分区: factor_values_20251121...'
CREATE TABLE IF NOT EXISTS factor_values_20251121 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-21 00:00:00') TO ('2025-11-22 00:00:00');

-- 分区 98: 2025-11-22
\echo '创建分区: factor_values_20251122...'
CREATE TABLE IF NOT EXISTS factor_values_20251122 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-22 00:00:00') TO ('2025-11-23 00:00:00');

-- 分区 99: 2025-11-23
\echo '创建分区: factor_values_20251123...'
CREATE TABLE IF NOT EXISTS factor_values_20251123 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-23 00:00:00') TO ('2025-11-24 00:00:00');

-- 分区 100: 2025-11-24
\echo '创建分区: factor_values_20251124...'
CREATE TABLE IF NOT EXISTS factor_values_20251124 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-24 00:00:00') TO ('2025-11-25 00:00:00');

-- 分区 101: 2025-11-25
\echo '创建分区: factor_values_20251125...'
CREATE TABLE IF NOT EXISTS factor_values_20251125 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-25 00:00:00') TO ('2025-11-26 00:00:00');

-- 分区 102: 2025-11-26
\echo '创建分区: factor_values_20251126...'
CREATE TABLE IF NOT EXISTS factor_values_20251126 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-26 00:00:00') TO ('2025-11-27 00:00:00');

-- 分区 103: 2025-11-27
\echo '创建分区: factor_values_20251127...'
CREATE TABLE IF NOT EXISTS factor_values_20251127 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-27 00:00:00') TO ('2025-11-28 00:00:00');

-- 分区 104: 2025-11-28
\echo '创建分区: factor_values_20251128...'
CREATE TABLE IF NOT EXISTS factor_values_20251128 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-28 00:00:00') TO ('2025-11-29 00:00:00');

-- 分区 105: 2025-11-29
\echo '创建分区: factor_values_20251129...'
CREATE TABLE IF NOT EXISTS factor_values_20251129 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-29 00:00:00') TO ('2025-11-30 00:00:00');

-- 分区 106: 2025-11-30
\echo '创建分区: factor_values_20251130...'
CREATE TABLE IF NOT EXISTS factor_values_20251130 PARTITION OF factor_values
    FOR VALUES FROM ('2025-11-30 00:00:00') TO ('2025-12-01 00:00:00');

-- 分区 107: 2025-12-01
\echo '创建分区: factor_values_20251201...'
CREATE TABLE IF NOT EXISTS factor_values_20251201 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-01 00:00:00') TO ('2025-12-02 00:00:00');

-- 分区 108: 2025-12-02
\echo '创建分区: factor_values_20251202...'
CREATE TABLE IF NOT EXISTS factor_values_20251202 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-02 00:00:00') TO ('2025-12-03 00:00:00');

-- 分区 109: 2025-12-03
\echo '创建分区: factor_values_20251203...'
CREATE TABLE IF NOT EXISTS factor_values_20251203 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-03 00:00:00') TO ('2025-12-04 00:00:00');

-- 分区 110: 2025-12-04
\echo '创建分区: factor_values_20251204...'
CREATE TABLE IF NOT EXISTS factor_values_20251204 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-04 00:00:00') TO ('2025-12-05 00:00:00');

-- 分区 111: 2025-12-05
\echo '创建分区: factor_values_20251205...'
CREATE TABLE IF NOT EXISTS factor_values_20251205 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-05 00:00:00') TO ('2025-12-06 00:00:00');

-- 分区 112: 2025-12-06
\echo '创建分区: factor_values_20251206...'
CREATE TABLE IF NOT EXISTS factor_values_20251206 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-06 00:00:00') TO ('2025-12-07 00:00:00');

-- 分区 113: 2025-12-07
\echo '创建分区: factor_values_20251207...'
CREATE TABLE IF NOT EXISTS factor_values_20251207 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-07 00:00:00') TO ('2025-12-08 00:00:00');

-- 分区 114: 2025-12-08
\echo '创建分区: factor_values_20251208...'
CREATE TABLE IF NOT EXISTS factor_values_20251208 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-08 00:00:00') TO ('2025-12-09 00:00:00');

-- 分区 115: 2025-12-09
\echo '创建分区: factor_values_20251209...'
CREATE TABLE IF NOT EXISTS factor_values_20251209 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-09 00:00:00') TO ('2025-12-10 00:00:00');

-- 分区 116: 2025-12-10
\echo '创建分区: factor_values_20251210...'
CREATE TABLE IF NOT EXISTS factor_values_20251210 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-10 00:00:00') TO ('2025-12-11 00:00:00');

-- 分区 117: 2025-12-11
\echo '创建分区: factor_values_20251211...'
CREATE TABLE IF NOT EXISTS factor_values_20251211 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-11 00:00:00') TO ('2025-12-12 00:00:00');

-- 分区 118: 2025-12-12
\echo '创建分区: factor_values_20251212...'
CREATE TABLE IF NOT EXISTS factor_values_20251212 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-12 00:00:00') TO ('2025-12-13 00:00:00');

-- 分区 119: 2025-12-13
\echo '创建分区: factor_values_20251213...'
CREATE TABLE IF NOT EXISTS factor_values_20251213 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-13 00:00:00') TO ('2025-12-14 00:00:00');

-- 分区 120: 2025-12-14
\echo '创建分区: factor_values_20251214...'
CREATE TABLE IF NOT EXISTS factor_values_20251214 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-14 00:00:00') TO ('2025-12-15 00:00:00');

-- 分区 121: 2025-12-15
\echo '创建分区: factor_values_20251215...'
CREATE TABLE IF NOT EXISTS factor_values_20251215 PARTITION OF factor_values
    FOR VALUES FROM ('2025-12-15 00:00:00') TO ('2025-12-16 00:00:00');

\echo '✓ 已创建 121 个分区'

-- 记录操作
INSERT INTO migration_log (operation, details)
VALUES ('create_partitions', 'Created 121 partitions from 2025-08-17 to 2025-12-15');

\echo ''
\echo '=========================================================================='
\echo '步骤3 完成: 所有分区已创建'
\echo '=========================================================================='
\echo ''
\echo '下一步: 执行 partition_step3_create_indexes.sql 创建索引'
\echo ''
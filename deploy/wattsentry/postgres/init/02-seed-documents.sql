-- 储能运维知识库 documents 种子数据
-- 与现有表结构完全兼容：doc_type 仍为 manual / fault_guide / inspection / faq
-- 可重复执行：按 id 幂等更新；原网优演示文档置为 archived，不再出现在列表和检索中。
--
-- 使用方式（在 deploy/postgres/init 中追加，或手动执行）：
--   psql -U rano -d rano -f documents.seed.sql
--
-- 入库前请把对应的 Markdown 文件放到 agent-service/data/raw/kb/，
-- 文件名与 doc_name 完全一致。

BEGIN;

-- 1. 归档原网优演示文档（仅初始化脚本里的 1~3 号）
UPDATE documents
SET status = 'archived'
WHERE id IN (1, 2, 3);

-- 2. 插入储能运维文档元数据
INSERT INTO documents (
    id, name, doc_name, doc_type, source, image_url, description,
    version, updated_at, applicable_scope, highlights, status
)
VALUES
-- ---------------------------------------------------------------- 设备手册
(101,
 '1500V 液冷储能系统运行维护手册',
 'storage_1500v_liquid_cooling_om.md',
 'manual',
 '厂商手册',
 NULL,
 '1500V 液冷储能系统的组成、运行操作、日常维护与安全注意事项。',
 'V3.2',
 DATE '2025-11-10',
 '1500V 液冷储能系统（电池舱 / 汇流柜 / 消防系统）',
 ARRAY['系统组成', '运行操作', '液冷维护', '安全注意事项'],
 'active'),

(102,
 'PCS-2500 储能变流器用户手册',
 'storage_pcs_2500_user_manual.md',
 'manual',
 '厂商手册',
 NULL,
 'PCS-2500 系列储能变流器的参数、启停流程、告警说明与维护要求。',
 'V2.1',
 DATE '2025-08-05',
 'PCS-2500 系列储能变流器',
 ARRAY['设备参数', '启停流程', '告警说明', '日常维护'],
 'active'),

(103,
 'EMS 能量管理系统操作手册',
 'storage_ems_operation_manual.md',
 'manual',
 '厂商手册',
 NULL,
 '电站 EMS 的监控、策略配置、功率调度与报表操作说明。',
 'V4.0',
 DATE '2026-03-12',
 '100MW 级储能电站 EMS',
 ARRAY['监控画面', '策略配置', '功率调度', '报表导出'],
 'active'),

(104,
 'BMS 电池管理系统故障代码手册',
 'storage_bms_fault_code_manual.md',
 'manual',
 '厂商手册',
 NULL,
 'BMS 告警分级、故障代码含义、复位条件与联动保护说明。',
 'V1.6',
 DATE '2026-01-20',
 'LFP 280Ah 液冷电池簇',
 ARRAY['告警分级', '故障代码', '复位条件', '联动保护'],
 'active'),

-- ---------------------------------------------------------------- 故障处理
(105,
 'PCS 过温 / 过流 / 直流母线故障处理指导书',
 'storage_pcs_fault_handling_guide.md',
 'fault_guide',
 '企业 SOP',
 NULL,
 'PCS 典型故障码的判别流程、隔离步骤、恢复条件与升级路径。',
 'V2.0',
 DATE '2026-02-18',
 'PCS-2500 系列故障码 E-0xx',
 ARRAY['过温降额', '过流保护', '直流母线故障', '故障升级'],
 'active'),

(106,
 '并网异常与调度考核处置指南',
 'storage_grid_compliance_guide.md',
 'fault_guide',
 '企业 SOP',
 NULL,
 '并网点电压 / 频率异常、功率因数考核与调度指令偏差的处置流程。',
 'V1.3',
 DATE '2025-12-01',
 '35kV / 110kV 并网储能电站',
 ARRAY['并网异常', '调度考核', '功率因数', '申诉流程'],
 'active'),

(107,
 '热失控早期预警与应急处置',
 'storage_thermal_runaway_response.md',
 'fault_guide',
 '企业 SOP',
 NULL,
 '电芯温升异常、可燃气体报警与热失控初期的隔离、疏散和消防联动流程。',
 'V1.1',
 DATE '2026-05-09',
 '液冷 / 风冷电池舱',
 ARRAY['早期预警', '可燃气体', '隔离疏散', '消防联动'],
 'active'),

-- ---------------------------------------------------------------- 运维规程
(108,
 '电池簇巡检作业指导书',
 'storage_battery_cluster_inspection.md',
 'inspection',
 '企业 SOP',
 NULL,
 '电池簇日巡检、月度巡检的项目、判定标准与记录要求。',
 'V2.3',
 DATE '2026-04-02',
 '液冷电池簇日常与月度巡检',
 ARRAY['日巡检', '月度巡检', '压差判定', '红外测温'],
 'active'),

(109,
 '储能电站月度检修规范',
 'storage_monthly_maintenance_spec.md',
 'inspection',
 '企业 SOP',
 NULL,
 '月度检修计划、停送电配合、换热器清洗与备件更换标准。',
 'V1.8',
 DATE '2026-03-25',
 '100MW 级储能电站',
 ARRAY['检修计划', '停送电', '换热器清洗', '备件更换'],
 'active'),

(110,
 '消防系统运维规程',
 'storage_fire_system_maintenance.md',
 'inspection',
 '企业 SOP',
 NULL,
 '可燃气体探测、灭火系统、排风联动与消防演练的运维要求。',
 'V1.4',
 DATE '2026-01-08',
 '电池舱消防系统',
 ARRAY['气体探测', '灭火系统', '排风联动', '消防演练'],
 'active'),

(111,
 'GB/T 36276 电力储能用锂离子电池 要点摘编',
 'storage_gbt36276_notes.md',
 'inspection',
 '国标摘编',
 NULL,
 '电芯与电池簇的验收、性能与安全试验要点摘编，用于巡检和验收对照。',
 '2023',
 DATE '2026-02-01',
 '电力储能用锂离子电池验收',
 ARRAY['验收要求', '性能试验', '安全试验', '判定标准'],
 'active'),

-- ---------------------------------------------------------------- FAQ / 案例
(112,
 '储能电站常见告警 FAQ',
 'storage_common_alarms_faq.md',
 'faq',
 '运行案例',
 NULL,
 '运行值班高频告警的原因速查、首轮处置与升级建议。',
 'V1.5',
 DATE '2026-06-15',
 '电站运行值班',
 ARRAY['告警速查', '首轮处置', '升级建议'],
 'active'),

(113,
 'PCS 降额类问题 FAQ',
 'storage_pcs_derating_faq.md',
 'faq',
 '运行案例',
 NULL,
 'PCS 过温降额、限功率、环境高温等问题的排查顺序与常见误区。',
 'V1.2',
 DATE '2026-05-20',
 'PCS-2500 系列',
 ARRAY['过温降额', '限功率', '高温工况', '排查顺序'],
 'active'),

(114,
 '典型故障案例汇编（2024-2025）',
 'storage_incident_casebook.md',
 'faq',
 '运行案例',
 NULL,
 '近两年典型故障的现象、原因、处置过程与整改措施。',
 'V1.0',
 DATE '2026-04-30',
 '全站运维',
 ARRAY['典型案例', '根因分析', '整改措施'],
 'active')
ON CONFLICT (id) DO UPDATE SET
    name             = EXCLUDED.name,
    doc_name         = EXCLUDED.doc_name,
    doc_type         = EXCLUDED.doc_type,
    source           = EXCLUDED.source,
    image_url        = EXCLUDED.image_url,
    description      = EXCLUDED.description,
    version          = EXCLUDED.version,
    updated_at       = EXCLUDED.updated_at,
    applicable_scope = EXCLUDED.applicable_scope,
    highlights       = EXCLUDED.highlights,
    status           = EXCLUDED.status;

-- 3. 把序列推到当前最大值之后
SELECT setval(
    pg_get_serial_sequence('documents', 'id'),
    GREATEST((SELECT MAX(id) FROM documents), 1),
    true
);

COMMIT;

-- 校验：应按类型看到 4 / 3 / 4 / 3 份 active 文档
-- SELECT doc_type, COUNT(*) FROM documents WHERE status = 'active' GROUP BY doc_type;

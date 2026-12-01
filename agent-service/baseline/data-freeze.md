# 数据冻结基线（data-freeze）

- 冻结时间：2026-11-30 20:44:25 CST
- 数据库：PostgreSQL 容器 `wattsentry-postgres`，数据库 `wattsentry`（本机 `127.0.0.1:5433`）
- 源文件目录：`agent-service/data/raw/kb/`
- 读取方式：`docker exec wattsentry-postgres psql -U wattsentry -d wattsentry`，所有查询位于 `BEGIN READ ONLY; ... COMMIT;` 事务中
- 指纹文件：`agent-service/baseline/corpus.sha256`（14 行，标准 `sha256sum` 格式）

## 1. 操作前后计数

| 表 | 操作前 | 操作后 | 是否变化 |
| --- | ---: | ---: | --- |
| `documents` | 14 | 14 | 否 |
| `parent_chunks` | 124 | 124 | 否 |

冻结全过程只执行 SELECT，未执行 INSERT / UPDATE / DELETE / COPY，也未运行入库脚本。

## 2. 精确 SQL

```sql
BEGIN READ ONLY;
SELECT count(*) FROM documents;
SELECT count(*) FROM parent_chunks;
SELECT doc_id, doc_name, count(*) AS chunks
FROM parent_chunks
GROUP BY doc_id, doc_name
ORDER BY doc_id;
SELECT id, doc_name, doc_type, status FROM documents ORDER BY id;
COMMIT;
```

124 个父块全部来自 `parent_chunks` 表；按 `doc_id` + `doc_name` 归属到 14 份文档，逐文档数量见下表。

## 3. 每文档父块分布

| doc_id | doc_name | 父块数 |
| ---: | --- | ---: |
| 101 | `storage_1500v_liquid_cooling_om.md` | 10 |
| 102 | `storage_pcs_2500_user_manual.md` | 8 |
| 103 | `storage_ems_operation_manual.md` | 8 |
| 104 | `storage_bms_fault_code_manual.md` | 9 |
| 105 | `storage_pcs_fault_handling_guide.md` | 11 |
| 106 | `storage_grid_compliance_guide.md` | 8 |
| 107 | `storage_thermal_runaway_response.md` | 9 |
| 108 | `storage_battery_cluster_inspection.md` | 8 |
| 109 | `storage_monthly_maintenance_spec.md` | 8 |
| 110 | `storage_fire_system_maintenance.md` | 10 |
| 111 | `storage_gbt36276_notes.md` | 9 |
| 112 | `storage_common_alarms_faq.md` | 7 |
| 113 | `storage_pcs_derating_faq.md` | 6 |
| 114 | `storage_incident_casebook.md` | 13 |
| **合计** | **14 份文档** | **124** |

## 4. 文档与源文件对应关系

| doc_id | doc_name | SHA-256 | 父块数 | 匹配状态 |
| ---: | --- | --- | ---: | --- |
| 101 | `storage_1500v_liquid_cooling_om.md` | `d9a353ddd13149ecd03434f5ef69270e370534f7795d7d0181cdf75d458fba8d` | 10 | 已匹配 |
| 102 | `storage_pcs_2500_user_manual.md` | `92c17c3348b9e8290addcb131f77cdb63a9f8c04a09ab71a4050c05f7ab86894` | 8 | 已匹配 |
| 103 | `storage_ems_operation_manual.md` | `d983a7d125ebb5838d4ceaff5cb745ced56a82973e898080b167380d1b3033ba` | 8 | 已匹配 |
| 104 | `storage_bms_fault_code_manual.md` | `740df40ee09664f8ab0aa4d9215fc5d8c25e576cdcdafa090cb3909418012acb` | 9 | 已匹配 |
| 105 | `storage_pcs_fault_handling_guide.md` | `8c720545e2d6b3c652daa782efbfc2043b08c5509a8a7906e3528f776212b088` | 11 | 已匹配 |
| 106 | `storage_grid_compliance_guide.md` | `dfd24c0a89874b13ef99fad32c478606497b2f920bb0b9ad8e0808093db5de00` | 8 | 已匹配 |
| 107 | `storage_thermal_runaway_response.md` | `0c69c7a76913628dcc420226424ca571da687124a8f46587803f9df3d42b6118` | 9 | 已匹配 |
| 108 | `storage_battery_cluster_inspection.md` | `cf36a3bb49e6af7911dba4117b11be5fc6603df0b5eb95ecff2f88e5241408b2` | 8 | 已匹配 |
| 109 | `storage_monthly_maintenance_spec.md` | `4320b9f737b8e46f20599b20e18cc62a445afef5795617ddaf27080a65849531` | 8 | 已匹配 |
| 110 | `storage_fire_system_maintenance.md` | `9c13cafdc2d2604545f44e2e580c6895a6e1196408416abb84a178e718d036ae` | 10 | 已匹配 |
| 111 | `storage_gbt36276_notes.md` | `4c3c3262c1451b18a72346b29f59f24978aaa893ddbbab0c07bcb7fa2e94151c` | 9 | 已匹配 |
| 112 | `storage_common_alarms_faq.md` | `c2d6e7e6f178493be476e9859afd8d279427f25a0e79507070bbb16270947c23` | 7 | 已匹配 |
| 113 | `storage_pcs_derating_faq.md` | `f12b8c9fcf02bb9426efab9ec60ec85aa33139fd80218020acaff441c44c3450` | 6 | 已匹配 |
| 114 | `storage_incident_casebook.md` | `e2ce5cd5dff44cd4ed70043a58cca37bf03ef9d9ba105fde56066071d3d7d9ed` | 13 | 已匹配 |

匹配规则：`documents.doc_name` 与 `data/raw/kb/` 下的 basename 精确相等（区分大小写），不做模糊匹配。

## 5. 未匹配项

### 数据库有、文件无

无。

### 文件有、数据库无

无。

当前 14 份文档与 14 个源文件完全一一对应，两侧都没有未匹配项。

## 6. 指纹校验

在 `agent-service/` 下执行：

```bash
sha256sum -c baseline/corpus.sha256
```

结果：14 行全部 `OK`。

## 7. 只读声明

本次冻结未修改数据库、未重灌数据、未修改任何源文件；`corpus.sha256` 仅记录源文件内容的 SHA-256。

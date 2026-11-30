export const DOC_TYPE_LABELS: Record<string, string> = {
  manual: '设备手册',
  fault_guide: '故障处理',
  inspection: '运维规程',
  faq: 'FAQ',
};

export function formatDocType(value: unknown): string {
  if (value === null || value === undefined) return '运维文档';
  const key = String(value);
  return DOC_TYPE_LABELS[key] ?? key;
}

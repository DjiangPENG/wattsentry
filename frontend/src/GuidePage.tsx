import { SiteHeader } from './SiteHeader';
import type { AuthSession } from './types';

const STEPS = [
  {
    index: '01',
    title: '先检索，再回答',
    description:
      '系统从设备手册、故障处理和巡检规程中召回相关片段，再结合上下文组织回答，避免脱离原文。',
  },
  {
    index: '02',
    title: '每个结论都能回到原文',
    description:
      '回答中的关键结论会标注章节来源，点击引用即可查看原文，方便核对与二次确认。',
  },
  {
    index: '03',
    title: '处置建议有边界',
    description:
      '高风险操作会先提示停机隔离，处置建议不替代现场规程与持证人员的判断。',
  },
];

interface GuidePageProps {
  session: AuthSession | null;
  onNavigate: (path: string) => void;
  onOpenProfile: (section: 'overview' | 'settings') => void;
  onLogout: () => void;
  onLogin: () => void;
}

export function GuidePage({
  session,
  onNavigate,
  onOpenProfile,
  onLogout,
  onLogin,
}: GuidePageProps) {
  return (
    <div className="public-page guide-page">
      <SiteHeader
        active="guide"
        session={session}
        onNavigate={onNavigate}
        onOpenProfile={onOpenProfile}
        onLogout={onLogout}
        onLogin={onLogin}
      />

      <main className="guide-main">
        <div className="guide-head">
          <h1>使用说明</h1>
          <p>WattSentry 把分散的设备资料整理成可检索、可引用、可追溯的运维知识。</p>
        </div>

        <ol className="guide-steps">
          {STEPS.map((step) => (
            <li key={step.index}>
              <span className="guide-step__index">{step.index}</span>
              <div>
                <h2>{step.title}</h2>
                <p>{step.description}</p>
              </div>
            </li>
          ))}
        </ol>

        <p className="guide-note">
          <strong>说明：</strong>演示文档为合成资料，现场操作请以厂商手册、现行规程和审核结果为准。
        </p>
      </main>
    </div>
  );
}

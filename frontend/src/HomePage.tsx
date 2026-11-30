import {
  CustomerServiceOutlined,
  DownOutlined,
  LoginOutlined,
  LogoutOutlined,
  RightOutlined,
  SettingOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { Alert, Button, Dropdown, Empty, Modal, Segmented, Skeleton } from 'antd';
import type { MenuProps } from 'antd';
import { useEffect, useState } from 'react';

import { AuthModal } from './AuthModal';
import { BrandMark } from './BrandMark';
import { DOC_TYPE_LABELS } from './docTypeLabels';
import { DocumentCard } from './DocumentCard';
import { listDocuments } from './api';
import type { AuthSession, DocType, KnowledgeDocument } from './types';

type DocFilter = DocType | 'all';

const TYPE_OPTIONS: Array<{ label: string; value: DocFilter }> = [
  { label: '全部', value: 'all' },
  { label: '设备手册', value: 'manual' },
  { label: '故障处理', value: 'fault_guide' },
  { label: '运维规程', value: 'inspection' },
  { label: 'FAQ', value: 'faq' },
];

const PRINCIPLES = [
  {
    index: '01',
    title: '父子块检索',
    en: 'PARENT-CHILD RETRIEVAL',
    description: '子块负责精准召回，父块负责补全上下文，结论不脱离原文。',
  },
  {
    index: '02',
    title: '引用可核验',
    en: 'TRACEABLE CITATION',
    description: '每一个结论都标注章节来源，点击即可回到原文核对。',
  },
  {
    index: '03',
    title: '操作有边界',
    en: 'GUARDED ACTIONS',
    description: '高风险操作先提示停机隔离，处置建议不替代现场规程与持证人员判断。',
  },
];

interface HomePageProps {
  session: AuthSession | null;
  initialAuthOpen?: boolean;
  initialConsultAfterLogin?: boolean;
  onAuthenticated: (session: AuthSession) => void;
  onLogout: () => void;
  onConsult: () => void;
  onRegister: () => void;
  onOpenProfile: (section: 'overview' | 'settings') => void;
}

export function HomePage({
  session,
  initialAuthOpen = false,
  initialConsultAfterLogin = initialAuthOpen,
  onAuthenticated,
  onLogout,
  onConsult,
  onRegister,
  onOpenProfile,
}: HomePageProps) {
  const [docType, setDocType] = useState<DocFilter>('all');
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [authOpen, setAuthOpen] = useState(initialAuthOpen);
  const [consultAfterLogin, setConsultAfterLogin] = useState(initialConsultAfterLogin);
  const [selected, setSelected] = useState<KnowledgeDocument | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    listDocuments(docType, controller.signal)
      .then(setDocuments)
      .catch((reason) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return;
        setError(reason instanceof Error ? reason.message : '文档加载失败');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [docType, reloadKey]);

  function openAuth(continueToAdvisor = false) {
    setConsultAfterLogin(continueToAdvisor);
    setAuthOpen(true);
  }

  function consult() {
    if (session) {
      onConsult();
      return;
    }
    openAuth(true);
  }

  function authenticated(nextSession: AuthSession) {
    onAuthenticated(nextSession);
    setAuthOpen(false);
    if (consultAfterLogin) onConsult();
    setConsultAfterLogin(false);
  }

  const docCount = loading ? '··' : error ? '—' : String(documents.length).padStart(2, '0');

  const userMenu: MenuProps = {
    items: [
      { key: 'overview', icon: <UserOutlined />, label: '我的主页' },
      { key: 'settings', icon: <SettingOutlined />, label: '个人中心' },
      { type: 'divider' },
      { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', danger: true },
    ],
    onClick: ({ key }) => {
      if (key === 'logout') {
        onLogout();
        return;
      }
      onOpenProfile(key === 'settings' ? 'settings' : 'overview');
    },
  };

  return (
    <div className="page-shell">
      <header className="site-header">
        <div className="site-header__inner">
          <a className="brand" href="/" aria-label="WattSentry储能运维助手首页">
            <BrandMark size={38} />
            <span className="brand__text">
              <strong>WattSentry</strong>
              <small>储能运维 · STORAGE OPS</small>
            </span>
          </a>
          <nav className="site-nav" aria-label="主导航">
            <a className="is-active" href="#documents">运维文档</a>
            <a href="#service">使用说明</a>
          </nav>
          <div className="site-actions">
            {session ? (
              <Dropdown menu={userMenu} trigger={['click']} placement="bottomRight">
                <button type="button" className="user-chip user-chip--menu">
                  <span className="user-chip__avatar">
                    {(session.user.displayName || session.user.username).slice(0, 1)}
                  </span>
                  <span className="user-chip__name">
                    {session.user.displayName || session.user.username}
                  </span>
                  <DownOutlined className="user-chip__caret" />
                </button>
              </Dropdown>
            ) : (
              <Button className="login-btn" icon={<LoginOutlined />} onClick={() => openAuth()}>
                登录
              </Button>
            )}
          </div>
        </div>
      </header>

      <main>
        <section className="hero">
          <div className="hero__inner">
            <div className="hero__copy">
              <p className="eyebrow eyebrow--light">
                <span className="eyebrow__dot" />
                WATTSENTRY · STORAGE OPS KNOWLEDGE
              </p>
              <h1 className="hero__title">
                让每一次运维，
                <br />
                都有<span className="hero__accent">据</span>可查。
              </h1>
              <p className="hero__lead">
                设备手册、故障处理、巡检规程与常见问题集中管理。
                <br />
                回答带引用，处置建议可追溯。
              </p>
              <div className="hero__actions">
                <Button
                  className="hero__cta"
                  type="primary"
                  size="large"
                  icon={<CustomerServiceOutlined />}
                  onClick={consult}
                >
                  让助手帮我查
                </Button>
                <a className="hero__link" href="#documents">
                  浏览文档库 <RightOutlined />
                </a>
              </div>
              <dl className="hero__metrics">
                <div>
                  <dt>当前文档</dt>
                  <dd>{docCount}</dd>
                </div>
                <div>
                  <dt>资料类型</dt>
                  <dd>04</dd>
                </div>
                <div>
                  <dt>引用可核验</dt>
                  <dd>
                    100<sup>%</sup>
                  </dd>
                </div>
              </dl>
            </div>

            <div className="hero__visual" aria-hidden="true">
              <div className="radar">
                <span className="radar__ring radar__ring--1" />
                <span className="radar__ring radar__ring--2" />
                <span className="radar__ring radar__ring--3" />
                <span className="radar__axis radar__axis--x" />
                <span className="radar__axis radar__axis--y" />
                <span className="radar__sweep" />
                <span className="radar__node radar__node--a" />
                <span className="radar__node radar__node--b" />
                <span className="radar__node radar__node--c" />
                <div className="radar__core">
                  <strong>ESS</strong>
                  <small>WATTSENTRY CORE</small>
                </div>
                <span className="radar__tag radar__tag--a">设备 · EQUIPMENT</span>
                <span className="radar__tag radar__tag--b">巡检 · INSPECTION</span>
                <span className="radar__tag radar__tag--c">故障 · FAULT</span>
              </div>
              <div className="hero__chip hero__chip--top">
                <span className="status-dot status-dot--lime" />
                知识库在线
                <em>LIVE</em>
              </div>
              <div className="hero__chip hero__chip--bottom">
                <span>引用可核验</span>
                <strong>100%</strong>
              </div>
            </div>
          </div>
        </section>

        <section className="documents-section" id="documents">
          <div className="section-head">
            <div>
              <p className="eyebrow eyebrow--dark">
                <span className="eyebrow__dot" />
                01 / DOCUMENT LIBRARY
              </p>
              <h2>储能运维文档库</h2>
              <p className="section-head__lead">按资料类型筛选，进入详情或直接向助手提问。</p>
            </div>
            <div className="section-count">
              <strong>{docCount}</strong>
              <span>份文档<br />持续更新</span>
            </div>
          </div>

          <div className="category-filter" aria-label="按文档类型筛选">
            <Segmented<DocFilter>
              className="library-filter"
              value={docType}
              options={TYPE_OPTIONS}
              onChange={setDocType}
            />
          </div>

          {error ? (
            <Alert
              className="documents-alert"
              type="error"
              showIcon
              message="文档加载失败"
              description={error}
              action={<Button onClick={() => setReloadKey((value) => value + 1)}>重新加载</Button>}
            />
          ) : null}

          {loading ? (
            <div className="document-grid" aria-label="文档加载中">
              {Array.from({ length: 3 }, (_, index) => (
                <div className="document-skeleton" key={index}>
                  <div className="document-skeleton__media" />
                  <div className="document-skeleton__body">
                    <Skeleton active paragraph={{ rows: 4 }} title={{ width: '70%' }} />
                  </div>
                </div>
              ))}
            </div>
          ) : error ? null : documents.length ? (
            <div className="document-grid">
              {documents.map((document) => (
                <DocumentCard key={document.id} document={document} onView={setSelected} />
              ))}
            </div>
          ) : (
            <div className="documents-empty">
              <Empty description="该类型暂时没有可展示的文档" />
            </div>
          )}
        </section>

        <section className="principles" id="service">
          <div className="principles__inner">
            <div className="principles__intro">
              <p className="eyebrow eyebrow--light">
                <span className="eyebrow__dot" />
                02 / HOW IT WORKS
              </p>
              <h2>
                答案要能
                <br />
                <em>落到依据上。</em>
              </h2>
              <p>
                从检索到引用，每一步都留下可核验的痕迹。<br />
                这是 WattSentry 对“可信”的定义。
              </p>
              <a className="principles__link" href="#documents">
                查看文档库 <RightOutlined />
              </a>
            </div>
            <ol className="principles__list">
              {PRINCIPLES.map((item) => (
                <li key={item.index}>
                  <span className="principles__index">{item.index}</span>
                  <div>
                    <strong>{item.title}</strong>
                    <small>{item.en}</small>
                    <p>{item.description}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>
      </main>

      <footer className="site-footer">
        <div className="site-footer__inner">
          <div className="site-footer__brand">
            <BrandMark size={30} />
            <span>WattSentry 储能运维助手</span>
          </div>
          <p>文档为演示合成资料，现场操作请以厂商手册、规程和审核结果为准。</p>
          <small>© 2026 WATTSENTRY · STORAGE OPS KNOWLEDGE</small>
        </div>
      </footer>

      <AuthModal
        open={authOpen}
        onCancel={() => {
          setAuthOpen(false);
          setConsultAfterLogin(false);
        }}
        onSuccess={authenticated}
        onRegister={onRegister}
      />

      <Modal
        open={selected !== null}
        title={null}
        footer={[
          <Button key="close" onClick={() => setSelected(null)}>关闭</Button>,
          <Button key="consult" type="primary" onClick={consult}>咨询助手</Button>,
        ]}
        onCancel={() => setSelected(null)}
        width={700}
        className="document-modal"
      >
        {selected ? (
          <div className="document-detail">
            <div className="document-detail__hero" data-type={selected.doc_type}>
              <p className="eyebrow eyebrow--light">
                <span className="eyebrow__dot" />
                DOC-{String(selected.id).padStart(3, '0')} · {DOC_TYPE_LABELS[selected.doc_type]}
              </p>
              <h2>{selected.name}</h2>
              <p className="document-detail__source">{selected.source}</p>
              {selected.description ? (
                <p className="document-detail__description">{selected.description}</p>
              ) : null}
            </div>
            <dl className="document-detail__meta">
              <div><dt>文档类型</dt><dd>{DOC_TYPE_LABELS[selected.doc_type]}</dd></div>
              <div><dt>适用范围</dt><dd>{selected.applicable_scope ?? '通用'}</dd></div>
              <div><dt>版本</dt><dd>{selected.version ?? '—'}</dd></div>
              <div><dt>文件</dt><dd>{selected.doc_name}</dd></div>
            </dl>
            <div className="document-detail__highlights">
              <h4>要点速览</h4>
              <ol>
                {selected.highlights.map((item, index) => (
                  <li key={item}>
                    <span>{String(index + 1).padStart(2, '0')}</span>
                    <strong>{item}</strong>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

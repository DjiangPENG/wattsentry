import { Alert, Button, Card, Input, Radio, Space, Typography } from 'antd';
import { useState } from 'react';

import type {
  ClarifyValue,
  GenericValue,
  InterruptPayload,
  InterruptValue,
  PlanDraft,
  PlanValue,
} from './types';

const { Paragraph, Text } = Typography;

interface InterruptCardProps {
  interrupt: InterruptPayload;
  submitting: boolean;
  onRespond: (value: unknown) => void;
}

function isClarify(value: InterruptValue): value is ClarifyValue {
  const candidate = value as ClarifyValue;
  return value.kind === 'clarify' && Array.isArray(candidate.questions);
}

function isPlan(value: InterruptValue): value is PlanValue {
  const candidate = value as PlanValue;
  return (
    value.kind === 'plan' &&
    Boolean(candidate.plan) &&
    Array.isArray(candidate.plan.items)
  );
}

function cloneDraft(plan: PlanDraft): PlanDraft {
  return JSON.parse(JSON.stringify(plan)) as PlanDraft;
}

function ClarifyCard({
  value,
  submitting,
  onRespond,
}: {
  value: ClarifyValue;
  submitting: boolean;
  onRespond: (value: unknown) => void;
}) {
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [texts, setTexts] = useState<Record<string, string>>({});

  function answerFor(questionId: string): string {
    return texts[questionId]?.trim() || selected[questionId] || '';
  }

  const complete = value.questions.every((question) => answerFor(question.id));

  return (
    <Card title="补充现场信息" size="small">
      <Space direction="vertical" size="middle" style={{ width: '100%' }}>
        {value.questions.map((question) => (
          <div key={question.id}>
            <Paragraph strong style={{ marginBottom: 8 }}>
              {question.text}
            </Paragraph>
            {question.options?.length ? (
              <Radio.Group
                value={selected[question.id]}
                onChange={(event) =>
                  setSelected((current) => ({
                    ...current,
                    [question.id]: event.target.value,
                  }))
                }
              >
                <Space direction="vertical">
                  {question.options.map((option) => (
                    <Radio key={option} value={option}>
                      {option}
                    </Radio>
                  ))}
                </Space>
              </Radio.Group>
            ) : null}
            {question.allow_text ? (
              <Input
                value={texts[question.id] ?? ''}
                placeholder="也可以直接输入"
                onChange={(event) =>
                  setTexts((current) => ({
                    ...current,
                    [question.id]: event.target.value,
                  }))
                }
              />
            ) : null}
          </div>
        ))}
        <Button
          type="primary"
          disabled={submitting || !complete}
          onClick={() =>
            onRespond(
              Object.fromEntries(
                value.questions.map((question) => [
                  question.id,
                  answerFor(question.id),
                ]),
              ),
            )
          }
        >
          提交
        </Button>
      </Space>
    </Card>
  );
}

function PlanCard({
  value,
  submitting,
  onRespond,
}: {
  value: PlanValue;
  submitting: boolean;
  onRespond: (value: unknown) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<PlanDraft>(() => cloneDraft(value.plan));
  const [error, setError] = useState<string | null>(null);
  const allowEdit = value.allow_edit !== false;

  function updateItem(index: number, patch: Partial<PlanDraft['items'][number]>) {
    setDraft((current) => ({
      ...current,
      items: current.items.map((item, itemIndex) =>
        itemIndex === index ? { ...item, ...patch } : item,
      ),
    }));
  }

  function submitEdit() {
    if (!draft.plan_name.trim()) {
      setError('方案名称不能为空');
      return;
    }
    if (!draft.items.length) {
      setError('至少保留一个方案项');
      return;
    }
    setError(null);
    onRespond({ action: 'edit', plan: draft });
  }

  return (
    <Card
      title={value.confirm_info || '确认保存处置方案'}
      size="small"
    >
      {!editing ? (
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          <div>
            <Text strong>{draft.plan_name}</Text>
            {draft.scenario ? (
              <Paragraph type="secondary" style={{ marginBottom: 0 }}>
                场景：{draft.scenario}
              </Paragraph>
            ) : null}
          </div>
          <ol style={{ paddingLeft: 20, margin: 0 }}>
            {draft.items.map((item, index) => (
              <li key={`${item.doc_id}-${index}`}>
                <Text strong>
                  {item.priority}. {item.doc_name}
                </Text>
                {item.recommendation_reason ? (
                  <Paragraph>推荐理由：{item.recommendation_reason}</Paragraph>
                ) : null}
                {item.action ? <Paragraph>建议动作：{item.action}</Paragraph> : null}
                {item.expected_effect ? (
                  <Paragraph>预期效果：{item.expected_effect}</Paragraph>
                ) : null}
              </li>
            ))}
          </ol>
          <Space>
            <Button
              type="primary"
              disabled={submitting}
              onClick={() => onRespond({ action: 'approve' })}
            >
              确认保存
            </Button>
            {allowEdit ? (
              <Button disabled={submitting} onClick={() => setEditing(true)}>
                编辑
              </Button>
            ) : null}
            <Button
              danger
              disabled={submitting}
              onClick={() => onRespond({ action: 'reject' })}
            >
              取消
            </Button>
          </Space>
        </Space>
      ) : (
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          <div>
            <Paragraph strong style={{ marginBottom: 4 }}>
              方案名称
            </Paragraph>
            <Input
              value={draft.plan_name}
              onChange={(event) =>
                setDraft((current) => ({
                  ...current,
                  plan_name: event.target.value,
                }))
              }
            />
          </div>
          <div>
            <Paragraph strong style={{ marginBottom: 4 }}>
              场景
            </Paragraph>
            <Input
              value={draft.scenario ?? ''}
              onChange={(event) =>
                setDraft((current) => ({
                  ...current,
                  scenario: event.target.value,
                }))
              }
            />
          </div>
          {draft.items.map((item, index) => (
            <Card key={`${item.doc_id}-${index}`} size="small">
              <Text strong>
                {item.doc_name}（文档 {item.doc_id}）
              </Text>
              <div style={{ marginTop: 8 }}>
                <Paragraph strong style={{ marginBottom: 4 }}>
                  建议动作
                </Paragraph>
                <Input.TextArea
                  value={item.action ?? ''}
                  autoSize={{ minRows: 2, maxRows: 4 }}
                  onChange={(event) =>
                    updateItem(index, { action: event.target.value })
                  }
                />
              </div>
              <div style={{ marginTop: 8 }}>
                <Paragraph strong style={{ marginBottom: 4 }}>
                  预期效果
                </Paragraph>
                <Input.TextArea
                  value={item.expected_effect ?? ''}
                  autoSize={{ minRows: 2, maxRows: 4 }}
                  onChange={(event) =>
                    updateItem(index, { expected_effect: event.target.value })
                  }
                />
              </div>
            </Card>
          ))}
          {error ? <Alert type="error" message={error} showIcon /> : null}
          <Space>
            <Button type="primary" disabled={submitting} onClick={submitEdit}>
              保存修改
            </Button>
            <Button
              disabled={submitting}
              onClick={() => {
                setDraft(cloneDraft(value.plan));
                setEditing(false);
                setError(null);
              }}
            >
              返回
            </Button>
          </Space>
        </Space>
      )}
    </Card>
  );
}

function GenericCard({
  value,
  submitting,
  onRespond,
}: {
  value: GenericValue;
  submitting: boolean;
  onRespond: (value: unknown) => void;
}) {
  const confirmInfo =
    typeof value.confirm_info === 'string'
      ? value.confirm_info
      : '请确认是否继续。';

  return (
    <Card title="待确认" size="small">
      <Space direction="vertical" size="middle" style={{ width: '100%' }}>
        <Paragraph>{confirmInfo}</Paragraph>
        <pre
          style={{
            background: '#fafafa',
            borderRadius: 6,
            margin: 0,
            maxHeight: 240,
            overflow: 'auto',
            padding: 12,
            whiteSpace: 'pre-wrap',
          }}
        >
          {JSON.stringify(value, null, 2)}
        </pre>
        <Space>
          <Button
            type="primary"
            disabled={submitting}
            onClick={() => onRespond({ action: 'approve' })}
          >
            确认
          </Button>
          <Button
            danger
            disabled={submitting}
            onClick={() => onRespond({ action: 'reject' })}
          >
            取消
          </Button>
        </Space>
      </Space>
    </Card>
  );
}

export function InterruptCard({
  interrupt,
  submitting,
  onRespond,
}: InterruptCardProps) {
  if (isClarify(interrupt.value)) {
    return (
      <ClarifyCard
        value={interrupt.value}
        submitting={submitting}
        onRespond={onRespond}
      />
    );
  }
  if (isPlan(interrupt.value)) {
    return (
      <PlanCard
        value={interrupt.value}
        submitting={submitting}
        onRespond={onRespond}
      />
    );
  }
  return (
    <GenericCard
      value={interrupt.value}
      submitting={submitting}
      onRespond={onRespond}
    />
  );
}

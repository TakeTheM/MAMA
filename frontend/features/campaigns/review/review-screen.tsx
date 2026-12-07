"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type KeyboardEvent, type ReactNode } from "react";
import { AppShell } from "@/components/ui/app-shell";
import { ConfirmBox } from "@/components/ui/confirm-box";
import { Icon } from "@/components/ui/icon";
import { UnsavedGuard } from "@/components/ui/unsaved-guard";
import ui from "@/components/ui/ui.module.css";
import { type Channel, campaignPath } from "@/lib/campaign-status";
import { useCampaign } from "../api-context";
import type { Campaign, ChannelCopy, RiskFinding } from "../model";
import { CopiesView, Feedback, Heading, LoadGate, PastStageNote, WrongStage, isPastStep } from "../shared";
import styles from "./review.module.css";

/** 04 검수 결과 · 수정 요청 (US-03). 위험 표현은 경고로 보여 주고, 승인은 사장님이 정한다. */
export function ReviewScreen({ campaignId }: { campaignId: string }) {
  const session = useCampaign(campaignId);
  return <AppShell>
    <LoadGate campaign={session.campaign} loadError={session.loadError} reload={session.reload}>{(campaign) => <>
      <Heading campaign={campaign} pending={session.pending} onCancel={() => session.run((api) => api.cancel(campaign.id), "캠페인을 취소했어요.")} />
      {campaign.status === "수정 요청" || campaign.status === "검수 대기"
        ? <ReviewBody key={campaign.id} campaign={campaign} session={session} />
        : isPastStep(campaign, 2)
          ? <PastReview campaign={campaign} />
          : <>
          <WrongStage campaign={campaign}>이 캠페인은 지금 ‘{campaign.status}’ 단계예요. <Link className={ui.textLink} href={campaignPath(campaign.id, campaign.status)}>지금 단계 화면으로 가기</Link></WrongStage>
          <Feedback pending={session.pending} error={session.error} notice={session.notice} />
        </>}
    </>}</LoadGate>
  </AppShell>;
}

type Session = ReturnType<typeof useCampaign>;
/** 검수가 아직 끝나지 않았을 때 결과를 다시 확인하는 간격 */
export const REVIEW_POLL_MS = 3000;

/** 버튼 한 번으로 고칠 수 있는 경고인가 (바꿀 문구가 있거나, 광고 표시 누락이라 #광고를 붙이면 되는 경우) */
export function canApply(finding: RiskFinding) {
  return (Boolean(finding.quote) && finding.replacement !== undefined) || finding.rule === "R1";
}

/**
 * 제안 하나를 문구에 넣는다. 위험 표현 자리만 바꿔서 앞서 고친 내용은 그대로 둔다.
 * 바꿀 수 없거나 표현을 찾을 수 없으면(이미 고친 경우) null.
 */
export function applyFinding(copy: ChannelCopy, finding: RiskFinding): ChannelCopy | null {
  if (!finding.quote || finding.replacement === undefined) {
    if (finding.rule !== "R1") return null;
    // 광고 표시 누락(R1)은 #광고를 맨 앞에 붙인다.
    return { ...copy, hashtags: ["#광고", ...copy.hashtags.filter((tag) => tag !== "#광고")] };
  }
  if (copy.caption.includes(finding.quote)) return { ...copy, caption: copy.caption.replace(finding.quote, finding.replacement) };
  const index = copy.hashtags.findIndex((tag) => tag.includes(finding.quote as string));
  if (index < 0) return null;
  const hashtags = [...copy.hashtags];
  hashtags[index] = hashtags[index].replace(finding.quote, finding.replacement);
  return { ...copy, hashtags: hashtags.filter((tag) => tag.trim()) };
}

function ReviewBody({ campaign, session }: { campaign: Campaign; session: Session }) {
  const router = useRouter();
  const channels = campaign.plan.channels;
  // 고친 문구는 '다시 검수 요청'과 함께 보낸다(백엔드는 검수 대기에서 문구를 따로 저장하지 않는다).
  const [base, setBase] = useState(campaign.updatedAt);
  const [drafts, setDrafts] = useState(() => structuredClone(campaign.drafts));
  const [applied, setApplied] = useState<string[]>([]);
  const [localError, setLocalError] = useState("");
  if (base !== campaign.updatedAt) {
    setBase(campaign.updatedAt); setDrafts(structuredClone(campaign.drafts)); setApplied([]); setLocalError("");
  }
  const allFindings = campaign.findings.map((finding) => ({ ...finding, applied: finding.applied || applied.includes(finding.id) }));
  const open = allFindings.filter((finding) => !finding.applied);
  const [active, setActive] = useState<Channel>(() => open[0]?.channel ?? channels[0]);
  const [editing, setEditing] = useState(false);
  const [confirmApprove, setConfirmApprove] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const { refresh } = session;
  // 다른 곳에서 요청한 검수가 진행 중이면 사장님이 새로고침하지 않아도 끝나는 대로 결과를 보여 준다.
  // 앞 조회가 끝난 뒤에 다음 조회를 예약해서 요청이 겹치지 않게 한다(겹치면 늦게 온 '검수 중' 응답이 완료 화면을 덮을 수 있다).
  useEffect(() => {
    if (!campaign.reviewPending) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      await refresh();
      if (!stopped) timer = setTimeout(poll, REVIEW_POLL_MS);
    };
    timer = setTimeout(poll, REVIEW_POLL_MS);
    return () => { stopped = true; clearTimeout(timer); };
  }, [campaign.reviewPending, refresh]);
  const copy = drafts[active] ?? { caption: "", hashtags: [] };
  const findings = allFindings.filter((finding) => finding.channel === active);
  const changed = JSON.stringify(drafts) !== JSON.stringify(campaign.drafts);
  const canEdit = campaign.allowedActions.includes("request-review") && !campaign.reviewPending;
  const canApprove = campaign.allowedActions.includes("approve") && campaign.canApprove && !changed;

  async function approve() {
    setConfirmApprove(false);
    const next = await session.run((api) => api.approve(campaign.id));
    if (next) router.push(`/campaigns/${encodeURIComponent(campaign.id)}/publishing/schedule`);
  }
  async function rereview() {
    setReviewing(true);
    const next = await session.run((api) => api.requestReview(campaign.id, changed ? drafts : undefined));
    setReviewing(false);
    if (!next) return;
    setEditing(false);
    setActive(next.findings[0]?.channel ?? active);
  }
  function apply(finding: RiskFinding) {
    const next = applyFinding(drafts[finding.channel] ?? { caption: "", hashtags: [] }, finding);
    if (!next) { setLocalError("문구가 바뀌어서 이 제안을 넣을 수 없어요. 직접 고친 뒤 다시 검수를 요청해 주세요."); return; }
    setLocalError("");
    setDrafts({ ...drafts, [finding.channel]: next });
    setApplied([...applied, finding.id]);
  }
  function onTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    const move = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!move) return;
    event.preventDefault();
    const next = channels[(channels.indexOf(active) + move + channels.length) % channels.length];
    setActive(next);
    document.getElementById(`review-tab-${next}`)?.focus();
  }

  return <>
    <UnsavedGuard when={changed} message="적용하거나 직접 고친 문구가 사라져요. 남기려면 ‘돌아가기’를 누르고 ‘다시 검수 요청’을 눌러 주세요." />
    {/* 안내 띠는 서버 검수 결과만 보여 준다. 제안을 적용할 때마다 띠가 바뀌면 화면이 새로 불러와진 것처럼 보여서, 고친 상태는 아래 승인 줄에서만 알린다. */}
    <ResultBanner campaign={campaign} openCount={campaign.findings.filter((finding) => !finding.applied).length} />
    {/* 휴대폰에서는 문구 → 경고 설명 → 승인 버튼 순서로 쌓인다(경고를 읽기 전에 승인 버튼부터 나오지 않게). */}
    <div className={styles.layout}>
      <section aria-label="검수한 문구" className={ui.stack} aria-busy={session.pending}>
        <div role="tablist" aria-label="채널" className={ui.tabs}>
          {channels.map((channel) => {
            const count = open.filter((finding) => finding.channel === channel).length;
            return <button key={channel} id={`review-tab-${channel}`} type="button" role="tab" className={ui.tab} aria-selected={channel === active} aria-controls="review-panel" tabIndex={channel === active ? 0 : -1} onKeyDown={onTabKey} onClick={() => setActive(channel)}>
              {channel}<span className={ui.count} data-alert={count > 0} aria-label={`위험 표현 ${count}개`}>{count}</span>
            </button>;
          })}
        </div>

        <div id="review-panel" role="tabpanel" aria-labelledby={`review-tab-${active}`} className={ui.card}>
          {editing ? <>
            <div><label htmlFor="edit-caption">캡션</label><textarea id="edit-caption" rows={6} value={copy.caption} disabled={session.pending} onChange={(event) => setDrafts({ ...drafts, [active]: { ...copy, caption: event.target.value } })} /></div>
            <div><label htmlFor="edit-tags">해시태그 <span className={ui.optional}>(띄어쓰기로 구분)</span></label><TagsInput key={active} tags={copy.hashtags} disabled={session.pending} onChange={(hashtags) => setDrafts({ ...drafts, [active]: { ...copy, hashtags } })} /></div>
            <div className={ui.actions}><button type="button" className={`${ui.secondary} ${ui.small}`} onClick={() => setEditing(false)}>고치기 마침</button></div>
          </> : <>
            <span className={styles.caption}>캡션</span>
            <p className={styles.copy}><Marked text={copy.caption} findings={findings} /></p>
            <p className={styles.tags}><Marked text={copy.hashtags.join(" ")} findings={findings} />{findings.filter((finding) => !finding.quote && !finding.applied).map((finding) => <mark key={finding.id} className={styles.missing}> 광고 표시 없음<sup>{findings.indexOf(finding) + 1}</sup></mark>)}</p>
            {canEdit && <div className={ui.alignRight}><button type="button" className={ui.ghost} disabled={session.pending} onClick={() => setEditing(true)}>직접 고치기</button></div>}
          </>}
        </div>
      </section>

      <aside aria-label="위험 표현 목록" className={ui.stack}>
        {findings.length ? findings.map((finding, index) => <FindingCard key={finding.id} finding={finding} index={index + 1} disabled={session.pending || !canEdit} onApply={() => apply(finding)} />)
          : <p className={ui.dashed}>{active} 문구에서 찾은 위험 표현이 없어요.</p>}
      </aside>

      <section aria-label="승인" className={`${ui.stack} ${styles.decisionArea}`}>
        <div className={styles.decision}>
          {changed
            ? <span id="approve-hint" className={ui.help} aria-live="polite"><strong>고친 문구로 다시 검수를 요청해 주세요</strong> 고친 내용은 아직 저장 전이에요. ‘다시 검수 요청’을 누르면 저장하고 검수해요.</span>
            : <span id="approve-hint" className={ui.help}>{approveHint(campaign, canApprove, open.length)}</span>}
          {/* 지금 눌러야 할 버튼을 진하게: 승인할 수 있으면 '승인', 고친 문구가 있거나 검수가 안 끝났으면 '다시 검수 요청' */}
          {(campaign.allowedActions.includes("request-review") || changed) && <button type="button" className={canApprove ? ui.secondary : ui.primary} disabled={session.pending || !campaign.allowedActions.includes("request-review")} onClick={() => { setConfirmApprove(false); void rereview(); }}>{reviewing ? "검수 중…" : "다시 검수 요청"}</button>}
          {!confirmApprove && <button type="button" className={`${canApprove ? ui.primary : ui.secondary} ${ui.off}`} disabled={!canApprove || session.pending} aria-describedby="approve-hint" onClick={() => (open.length ? setConfirmApprove(true) : void approve())}>승인</button>}
        </div>
        {confirmApprove && <ConfirmBox id="approve" title={`경고 ${open.length}개가 남아 있어요. 이대로 승인할까요?`} confirmLabel="그대로 승인" pendingLabel="승인 중…" pending={session.pending}
          onCancel={() => setConfirmApprove(false)} onConfirm={() => void approve()}>
          승인한 계정과 시각이 상태 기록에 남아요. 위험 표현을 확인한 뒤 결정해 주세요.
        </ConfirmBox>}
        {reviewing && <p role="status" className={ui.help}>AI가 문구를 다시 검수하고 있어요. 끝나면 이 화면에 결과가 바로 나와요.</p>}
        {localError && <p role="alert" className={ui.error}>{localError}</p>}
        <Feedback pending={session.pending} error={session.error} notice={session.notice} />
      </section>
    </div>
  </>;
}

function ResultBanner({ campaign, openCount }: { campaign: Campaign; openCount: number }) {
  if (campaign.reviewPending) return <Banner tone="info" title="검수하고 있어요"><span>끝나면 자동으로 결과를 보여 드려요. 새로고침하지 않아도 돼요.</span></Banner>;
  if (campaign.rejectionReason && campaign.status === "수정 요청") {
    return <Banner tone="alert" title="플랫폼에서 반려된 광고예요">
      <span>반려 사유: {campaign.rejectionReason}</span>
      <span>문구나 상품 정보를 고친 뒤 다시 검수를 요청해 주세요.</span>
    </Banner>;
  }
  if (campaign.reviewError) return <Banner tone="alert" title="검수를 마치지 못했어요"><span>{campaign.reviewError}</span></Banner>;
  if (campaign.status === "수정 요청") return <Banner tone="alert" title="문구를 고친 뒤 다시 검수를 요청해 주세요"><span>다시 검수를 마치면 승인할 수 있어요.</span></Banner>;
  if (campaign.canApprove && openCount > 0) {
    return <Banner tone="warn" title={`위험 표현 ${openCount}개를 찾았어요`}><span>고쳐 쓴 문장을 적용하거나 직접 고치는 걸 권해요. 내용을 확인했다면 그대로 승인할 수도 있어요.</span></Banner>;
  }
  if (campaign.canApprove) return <Banner tone="ok" title="위험 표현이 없어요"><span>문구를 한 번 더 확인하고 ‘승인’을 눌러 주세요. AI 검수만으로는 승인되지 않아요.</span></Banner>;
  return <Banner tone="info" title="검수 결과를 기다리고 있어요"><span>결과가 나오면 자동으로 보여 드려요.</span></Banner>;
}
function approveHint(campaign: Campaign, canApprove: boolean, openCount: number) {
  if (canApprove) return openCount ? `경고 ${openCount}개를 확인했다면 그대로 승인할 수 있어요` : "위험 표현이 없어요. 문구를 확인하고 승인해 주세요.";
  if (campaign.reviewError) return "검수를 마쳐야 승인할 수 있어요";
  return "고친 문구로 다시 검수해야 승인할 수 있어요";
}
/** alert: 고쳐야 승인 가능 · warn: 경고지만 승인 가능 · info: 기다리는 중 · ok: 경고 없음 */
const BANNER = { alert: [ui.alertBox, "warning"], warn: [ui.warnBox, "warning"], info: [ui.infoBox, "clock"], ok: [ui.okBox, "check"] } as const;
function Banner({ tone, title, children }: { tone: keyof typeof BANNER; title: string; children: ReactNode }) {
  const [className, icon] = BANNER[tone];
  return <div role="status" className={className}><Icon name={icon} size={22} /><div><strong>{title}</strong>{children}</div></div>;
}

/** 승인 뒤에 검수 화면을 열면: 승인된 문구와 그때 받은 경고를 읽기 전용으로 */
function PastReview({ campaign }: { campaign: Campaign }) {
  return <>
    <PastStageNote campaign={campaign} />
    <div className={`${ui.columns} ${ui.columnsWide}`}>
      <CopiesView campaign={campaign} title="승인된 문구" />
      <aside aria-label="검수 때 받은 경고" className={ui.stack}>
        <h2 className={styles.asideTitle}>검수 때 받은 경고 {campaign.findings.length}개</h2>
        {campaign.findings.length
          ? campaign.findings.map((finding, index) => <FindingCard key={finding.id} finding={finding} index={index + 1} channel={finding.channel} />)
          : <p className={ui.dashed}>검수에서 찾은 위험 표현이 없었어요.</p>}
      </aside>
    </div>
  </>;
}

/** 캡션 안의 위험 표현을 찾아 번호와 함께 강조하고, 제안을 적용한 자리는 바뀐 문구를 초록 밑줄로 보여 준다 */
function Marked({ text, findings }: { text: string; findings: RiskFinding[] }) {
  const marks = findings.map((finding, index) => ({ finding, no: index + 1, fixed: finding.applied, needle: finding.applied ? finding.replacement : finding.quote }))
    .filter((mark): mark is typeof mark & { needle: string } => Boolean(mark.needle));
  const parts: ReactNode[] = [];
  let rest = text;
  let key = 0;
  while (rest) {
    const hit = marks.map((mark) => ({ ...mark, at: rest.indexOf(mark.needle) })).filter((mark) => mark.at >= 0).sort((x, y) => x.at - y.at)[0];
    if (!hit) { parts.push(rest); break; }
    parts.push(rest.slice(0, hit.at));
    parts.push(hit.fixed
      ? <ins key={key++} className={styles.fixed}><span>{hit.needle}</span><sup>{hit.no}</sup></ins>
      : <mark key={key++}><span>{hit.needle}</span><sup><JumpToFinding id={hit.finding.id} no={hit.no} /></sup></mark>);
    rest = rest.slice(hit.at + hit.needle.length);
  }
  return <>{parts}</>;
}

const parseTags = (text: string) => text.split(/\s+/).filter(Boolean).map((tag) => (tag.startsWith("#") ? tag : `#${tag}`));

/**
 * 해시태그를 한 줄로 고치는 입력칸. 입력한 글자(띄어쓰기 포함)는 그대로 두고 태그 목록만 바꿔 알린다.
 * 매번 태그를 다시 합쳐서 보여 주면 띄어쓰기가 지워져 새 태그를 쓸 수 없다.
 */
function TagsInput({ tags, disabled, onChange }: { tags: string[]; disabled: boolean; onChange: (tags: string[]) => void }) {
  const [text, setText] = useState(() => tags.join(" "));
  // 밖에서 태그가 바뀌면(제안 적용 등) 입력칸도 맞춘다.
  if (parseTags(text).join(" ") !== tags.join(" ")) setText(tags.join(" "));
  return <input id="edit-tags" type="text" value={text} disabled={disabled} onChange={(event) => { setText(event.target.value); onChange(parseTags(event.target.value)); }} onBlur={() => setText(tags.join(" "))} />;
}

const cardId = (id: string) => `finding-card-${id}`;
/**
 * 문구 속 번호를 누르면 그 경고 카드로 옮겨 간다. 휴대폰에서는 카드가 문구 아래로 내려가서
 * 번호만 보고 카드를 찾으려면 계속 스크롤해야 했다.
 */
function JumpToFinding({ id, no }: { id: string; no: number }) {
  return <button type="button" className={styles.jump} aria-label={`경고 ${no} 설명 보기`} onClick={() => {
    const card = document.getElementById(cardId(id));
    if (!card) return;
    const smooth = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    card.scrollIntoView?.({ behavior: smooth ? "smooth" : "auto", block: "center" });
    card.focus({ preventScroll: true });
  }}>{no}</button>;
}

function FindingCard({ finding, index, disabled = true, onApply, channel }: { finding: RiskFinding; index: number; disabled?: boolean; onApply?: () => void; channel?: Channel }) {
  return <article id={cardId(finding.id)} tabIndex={-1} className={`${ui.card} ${styles.finding}`} data-applied={finding.applied} aria-labelledby={`finding-${finding.id}`}>
    <div className={styles.findingHead}><span className={styles.no}>{index}</span><span className={styles.rule}>{finding.rule} {finding.ruleLabel}</span>{channel && <span className={styles.channel}>{channel}</span>}{finding.applied && <span className={styles.done}><Icon name="check" size={14} />적용됨</span>}</div>
    <h3 id={`finding-${finding.id}`}>{finding.title}</h3>
    <p className={styles.reason}>{finding.reason}</p>
    {finding.source && <a className={styles.source} href={finding.source.url} target="_blank" rel="noopener noreferrer"><Icon name="link" size={16} />근거 자료: {finding.source.title}<span className={ui.srOnly}> (새 창)</span></a>}
    <div className={styles.suggestion}>
      <span>이렇게 바꿔 보세요</span>
      {finding.quote && finding.replacement !== undefined && <p className={styles.swap}><del>{finding.quote}</del><span aria-hidden="true">→</span><ins>{finding.replacement || "(지우기)"}</ins></p>}
      {finding.suggestion !== finding.replacement && <p>{finding.suggestion}</p>}
    </div>
    {!onApply ? null : canApply(finding)
      ? <div className={ui.alignRight}><button type="button" className={`${ui.primary} ${ui.small}`} disabled={disabled || finding.applied} onClick={onApply}>{finding.applied ? "적용됨" : finding.quote && finding.replacement !== undefined ? "적용" : "#광고 붙이기"}</button></div>
      : !finding.applied && <p className={ui.help}>자동으로 바꿀 문구가 없어요. ‘직접 고치기’로 고쳐 주세요.</p>}
  </article>;
}

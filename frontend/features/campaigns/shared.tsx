"use client";

import type { ReactNode } from "react";
import { CampaignHeading } from "@/components/ui/campaign-heading";
import { LoadGate as CommonLoadGate } from "@/components/ui/load-gate";
import Link from "next/link";
import { CHANNELS, activeStep, campaignPath, canceledFrom, money } from "@/lib/campaign-status";
import { parseNumberInput } from "@/lib/number-input";
import ui from "@/components/ui/ui.module.css";
import { type Campaign, ApiError } from "./model";
import { LoginAgainLink } from "@/components/ui/login-again-link";

/** 캠페인 화면용 불러오기 게이트 (공통 LoadGate에 캠페인 타입을 정해 둠) */
export function LoadGate({ campaign, loadError, reload, children }: {
  campaign: Campaign | null; loadError: ApiError | null; reload: () => void; children: (campaign: Campaign) => ReactNode;
}) {
  return <CommonLoadGate data={campaign} loadError={loadError} reload={reload}>{children}</CommonLoadGate>;
}

/** 상태 헤더 + 취소. 취소 가능 여부는 백엔드 응답(allowedActions)을 따른다. */
export function Heading({ campaign, pending, onCancel }: { campaign: Campaign; pending: boolean; onCancel: () => Promise<unknown> }) {
  return <CampaignHeading
    campaignId={campaign.id} name={campaign.name} status={campaign.status} pending={pending} canceledFrom={canceledFrom(campaign.status, campaign.history)}
    product={campaign.plan.productName} channels={campaign.plan.channels}
    onCancel={campaign.allowedActions.includes("cancel") ? async () => Boolean(await onCancel()) : undefined}
  />;
}

export function EditConflictNotice({ visible }: { visible: boolean }) {
  return visible && <p role="status" className={ui.dashed}>다른 탭에서 수정한 내용이 있어요. 지금 입력한 내용을 저장하면 해당 변경을 덮어쓸 수 있어요.</p>;
}

export function Feedback({ pending, error, notice, id = "action-error" }: { pending: boolean; error: ApiError | null; notice: string; id?: string }) {
  return <div className={ui.feedback}>
    {pending && <p role="status">요청을 처리하고 있습니다…</p>}
    {error && <p id={id} role="alert" className={ui.error}>{error.message}{error.code === "unauthorized" && <> <LoginAgainLink className={ui.textLink} /></>}</p>}
    <p role="status" aria-live="polite" className={ui.success}>{notice}</p>
  </div>;
}

/** 지금 상태에서 이 화면의 작업을 할 수 없을 때 보여 줄 안내 */
export function WrongStage({ campaign, children }: { campaign: Campaign; children?: ReactNode }) {
  return <div className={ui.dashed} role="note"><p>{campaign.status === "취소" ? "취소된 캠페인입니다. 저장된 기록만 확인할 수 있습니다." : children ?? "현재 상태에서는 이 화면의 작업을 할 수 없어요."}</p></div>;
}

/** 이 화면의 단계(stepIndex)를 이미 지나왔는가. 지나왔으면 저장된 내용을 읽기 전용으로 보여 준다. */
export function isPastStep(campaign: Campaign, stepIndex: number) {
  if (campaign.status === "성과 평가 완료") return true;
  return activeStep(campaign.status, canceledFrom(campaign.status, campaign.history)) > stepIndex;
}

/** 지난 단계 화면 위쪽 안내 + 지금 단계로 가는 길 */
export function PastStageNote({ campaign }: { campaign: Campaign }) {
  return <div className={ui.dashed} role="note"><p>
    {campaign.status === "취소" ? "취소된 캠페인이에요. 저장된 내용만 볼 수 있어요." : <>이 단계는 마쳤어요. 저장된 내용을 보여 드려요. 지금은 ‘{campaign.status}’ 단계예요. <Link className={ui.textLink} href={campaignPath(campaign.id, campaign.status)}>지금 단계 화면으로 가기</Link></>}
  </p></div>;
}

/** 기획 내용 읽기 전용 */
export function PlanFacts({ campaign }: { campaign: Campaign }) {
  const plan = campaign.plan;
  const won = (value: string) => { const amount = parseNumberInput(value); return amount === null ? value : money(amount); };
  const rows: [string, string][] = [
    ["상품명", plan.productName], ["상품 특징", plan.productDescription], ["가격", plan.price ? won(plan.price) : ""],
    ["카테고리", plan.category], ["광고 목표", plan.goal], ["채널", plan.channels.join(", ")],
    ["예산", plan.budgetAmount ? `${won(plan.budgetAmount)}, ${plan.budgetDays}일` : ""],
  ];
  return <section className={ui.card} aria-labelledby="plan-facts-title"><h2 id="plan-facts-title">기획 내용</h2>
    <dl className={ui.facts}>{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || "—"}</dd></div>)}</dl>
  </section>;
}

/** 채널별 문구 읽기 전용 (승인 뒤에는 승인된 문구) */
export function CopiesView({ campaign, title }: { campaign: Campaign; title: string }) {
  const channels = CHANNELS.filter((channel) => campaign.drafts[channel]);
  return <section className={ui.card} aria-labelledby="copies-title"><h2 id="copies-title">{title}</h2>
    {channels.length ? channels.map((channel) => {
      const copy = campaign.drafts[channel]!;
      return <div key={channel} className={ui.copyBlock}><strong>{channel}</strong><p>{copy.caption}</p>{copy.hashtags.length > 0 && <p className={ui.help}>{copy.hashtags.join(" ")}</p>}</div>;
    }) : <p className={ui.help}>저장된 문구가 없어요.</p>}
  </section>;
}

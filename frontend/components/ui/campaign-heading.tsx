"use client";

import Link from "next/link";
import { useState } from "react";
import { type CampaignStatus, STEPS, stepNote, stepPath, stepStates } from "@/lib/campaign-status";
import { ConfirmBox } from "./confirm-box";
import { StatusBadge } from "./status-badge";
import ui from "./ui.module.css";

/**
 * 캠페인 화면 위쪽(경로·이름·상태·취소·진행 단계).
 * 취소 버튼은 백엔드 응답이 취소를 허용할 때(onCancel 전달)만 보인다 (US-06).
 * 마친 단계는 눌러서 그때 저장된 내용을 다시 볼 수 있다(campaignId가 있을 때).
 */
export function CampaignHeading({ campaignId, name, status, product, channels = [], canceledFrom, onCancel, pending = false }: {
  campaignId?: string; name: string; status: CampaignStatus; product?: string; channels?: string[]; canceledFrom?: CampaignStatus;
  onCancel?: () => Promise<boolean> | void; pending?: boolean;
}) {
  const [confirming, setConfirming] = useState(false);
  const states = stepStates(status, canceledFrom);
  return <section className={ui.campaignHeading} aria-label="캠페인 개요">
    <p className={ui.breadcrumb}><Link href="/">캠페인</Link><span aria-hidden="true">›</span><span>{name}</span></p>
    <div className={ui.headRow}>
      <div className={ui.titleRow}><h1>{name}</h1><StatusBadge status={status} /></div>
      {onCancel && !confirming && <button type="button" className={ui.ghost} disabled={pending} onClick={() => setConfirming(true)}>캠페인 취소</button>}
    </div>
    {(product?.trim() || channels.length > 0) && <dl className={ui.product}>
      {product?.trim() && <div><dt>상품</dt><dd>{product}</dd></div>}
      {channels.length > 0 && <div><dt>채널</dt><dd>{channels.join(", ")}</dd></div>}
    </dl>}
    {onCancel && confirming && <ConfirmBox id="cancel" title="이 캠페인을 취소할까요?" confirmLabel="취소하기" pendingLabel="취소 중…" pending={pending}
      onCancel={() => setConfirming(false)} onConfirm={async () => { const done = await onCancel(); if (done !== false) setConfirming(false); }}>
      취소하면 되돌릴 수 없어요. 문구 수정·검수·게시 기록을 더 할 수 없고 저장된 기록만 남아요.
    </ConfirmBox>}
    <div className={ui.stepScroll}>
      <ol className={ui.steps} aria-label="진행 단계">{STEPS.map((label, index) => {
        const state = states[index];
        const here = state !== "done" && state !== "todo";
        const text = <><span>{String(index + 1).padStart(2, "0")}</span><span className={ui.stepLabel}> {label}</span></>;
        return <li key={label} data-state={state} aria-current={here || (status === "성과 평가 완료" && index === STEPS.length - 1) ? "step" : undefined}>
          <span aria-hidden="true" />
          {state === "done" && campaignId ? <Link href={stepPath(campaignId, index)}>{text}</Link> : <span>{text}</span>}
          {(here || (status === "성과 평가 완료" && index === STEPS.length - 1)) && <small>{stepNote(status)}</small>}
        </li>;
      })}</ol>
    </div>
  </section>;
}

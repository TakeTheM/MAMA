// 상태 이름은 docs/domain/03-rules-states-llm.md와 똑같이 쓴다.
// 이 파일은 화면 표시(배지 색, 진행 단계, 이동할 화면)만 정한다. 상태 전이 허용 여부는 백엔드(지금은 mock)가 정한다.
export type CampaignStatus =
  | "기획중" | "초안 생성됨" | "검수 대기" | "수정 요청" | "승인됨"
  | "게시 예약됨" | "플랫폼 반려" | "집행중" | "일시정지" | "종료" | "성과 평가 완료" | "취소";

export type Channel = "인스타그램" | "X" | "틱톡";
export const CHANNELS: Channel[] = ["인스타그램", "X", "틱톡"];

/**
 * 배지 색은 '누가 무엇을 해야 하는지'로 나눈다.
 * red: 사장님이 고쳐야 함 · yellow: 확인하고 결정할 일이 있음 · blue: 준비 중(게시 전) · green: 플랫폼에서 집행 중
 * ink: 끝까지 마침 · gray: 취소
 */
export type Tone = "red" | "yellow" | "blue" | "green" | "ink" | "gray";
export function statusTone(status: CampaignStatus): Tone {
  switch (status) {
    case "수정 요청": case "플랫폼 반려": return "red";
    case "검수 대기": case "일시정지": case "종료": return "yellow";
    case "기획중": case "초안 생성됨": case "승인됨": case "게시 예약됨": return "blue";
    case "집행중": return "green";
    case "성과 평가 완료": return "ink";
    case "취소": return "gray";
  }
}

export const STEPS = ["기획", "초안", "검수·승인", "게시", "집행", "성과"] as const;
/** 지금 머물러 있는 단계(0~5). 승인됨·게시 예약됨은 둘 다 '게시' 단계(예약하고 올리기)다. */
export function activeStep(status: CampaignStatus, canceledFrom?: CampaignStatus): number {
  switch (status) {
    case "기획중": return 0;
    case "초안 생성됨": return 1;
    case "검수 대기": case "수정 요청": return 2;
    case "승인됨": case "게시 예약됨": case "플랫폼 반려": return 3;
    case "집행중": case "일시정지": return 4;
    case "종료": case "성과 평가 완료": return 5;
    case "취소": return canceledFrom && canceledFrom !== "취소" ? activeStep(canceledFrom) : 0;
  }
}

/** 진행 단계 한 칸의 상태: 마침 / 지금 / 멈춤(반려·수정 요청) / 취소됨 / 아직 */
export type StepState = "done" | "current" | "blocked" | "canceled" | "todo";
export function stepStates(status: CampaignStatus, canceledFrom?: CampaignStatus): StepState[] {
  const at = activeStep(status, canceledFrom);
  const here: StepState = status === "성과 평가 완료" ? "done"
    : status === "취소" ? "canceled"
      : status === "플랫폼 반려" || status === "수정 요청" ? "blocked" : "current";
  return STEPS.map((_, index) => (index < at ? "done" : index === at ? here : "todo"));
}

/** 지금 단계 아래에 붙이는 짧은 설명 (같은 단계 안에서 어디까지 왔는지) */
export function stepNote(status: CampaignStatus): string {
  switch (status) {
    case "기획중": return "작성 중";
    case "초안 생성됨": return "확인 중";
    case "검수 대기": return "승인 대기";
    case "수정 요청": return "수정 요청";
    case "승인됨": return "예약 전";
    case "게시 예약됨": return "게시 대기";
    case "플랫폼 반려": return "플랫폼 반려";
    case "집행중": return "집행 중";
    case "일시정지": return "일시정지";
    case "종료": return "성과 입력 대기";
    case "성과 평가 완료": return "평가 완료";
    case "취소": return "취소됨";
  }
}

/** 지난 단계를 다시 볼 화면. 지금 단계가 아니면 그 화면은 저장된 내용을 읽기 전용으로 보여 준다. */
export function stepPath(id: string, step: number): string {
  const base = `/campaigns/${encodeURIComponent(id)}`;
  return [`${base}/plan`, `${base}/draft`, `${base}/review`, `${base}/publishing/schedule`, `${base}/publishing`, `${base}/performance`][step];
}

/** 취소된 캠페인이 어느 상태에서 취소됐는지 (진행 단계 표시용) */
export function canceledFrom(status: CampaignStatus, history: { from: CampaignStatus; to: CampaignStatus }[]): CampaignStatus | undefined {
  return status === "취소" ? [...history].reverse().find((entry) => entry.to === "취소")?.from : undefined;
}

/** 캠페인 상태별로 사장님이 열어야 할 화면 */
export function campaignPath(id: string, status: CampaignStatus): string {
  const base = `/campaigns/${encodeURIComponent(id)}`;
  switch (status) {
    case "기획중": return `${base}/plan`;
    case "초안 생성됨": return `${base}/draft`;
    case "검수 대기": case "수정 요청": return `${base}/review`;
    case "승인됨": return `${base}/publishing/schedule`;
    case "게시 예약됨": case "플랫폼 반려": case "집행중": case "일시정지": case "취소": return `${base}/publishing`;
    case "종료": case "성과 평가 완료": return `${base}/performance`;
  }
}

export function formatTime(value?: string) {
  if (!value) return "아직 기록되지 않음";
  return new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short",
  }).format(new Date(value));
}

/** 목록의 짧은 시각 표시 (예: 11.02 14:20, 한국 시간) */
export function formatShortTime(value: string) {
  const parts = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(new Date(value));
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${get("month")}.${get("day")} ${get("hour")}:${get("minute")}`;
}

export const money = (amount: number) => `${amount.toLocaleString("ko-KR")}원`;

/** ROAS(%)를 광고비와 매출의 비교로 표시한다. */
export function roasVerdict(roas: number | null): { tone: "good" | "bad" | "none"; ratio: string; text: string } {
  if (roas === null) return { tone: "none", ratio: "", text: "광고비가 0원이라 계산할 수 없어요" };
  const ratio = `${(roas / 100).toLocaleString("ko-KR", { maximumFractionDigits: 1 })}배`;
  if (roas === 100) return { tone: "none", ratio, text: "광고비와 매출이 같아요" };
  return roas > 100
    ? { tone: "good", ratio, text: "광고비보다 매출이 많아요" }
    : { tone: "bad", ratio, text: "광고비보다 매출이 적어요" };
}

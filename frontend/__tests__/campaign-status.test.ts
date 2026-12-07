import { expect, test } from "vitest";
import { roasVerdict, statusTone, stepNote, stepStates } from "../lib/campaign-status";

test("진행 단계: 마친 단계·지금 단계·멈춘 단계·취소를 구분한다", () => {
  expect(stepStates("승인됨")).toEqual(["done", "done", "done", "current", "todo", "todo"]);
  expect(stepStates("게시 예약됨")).toEqual(["done", "done", "done", "current", "todo", "todo"]);
  expect(stepNote("승인됨")).not.toBe(stepNote("게시 예약됨"));
  expect(stepStates("집행중")).toEqual(["done", "done", "done", "done", "current", "todo"]);
  // 게시 전에 반려됐으므로 '게시' 단계에서 멈춘다(집행까지 칠하지 않는다)
  expect(stepStates("플랫폼 반려")).toEqual(["done", "done", "done", "blocked", "todo", "todo"]);
  expect(stepStates("취소", "초안 생성됨")).toEqual(["done", "canceled", "todo", "todo", "todo", "todo"]);
  expect(stepStates("성과 평가 완료")).toEqual(Array(6).fill("done"));
});

test("배지 색은 해야 할 일로 나눈다", () => {
  expect(statusTone("플랫폼 반려")).toBe("red");
  expect(statusTone("검수 대기")).toBe("yellow");
  expect(statusTone("종료")).toBe("yellow");
  expect(statusTone("게시 예약됨")).toBe("blue");
  expect(statusTone("집행중")).toBe("green");
  expect(statusTone("성과 평가 완료")).toBe("ink");
  expect(statusTone("취소")).toBe("gray");
});

test("ROAS 100% 미만이면 손해, 이상이면 이익으로 알리고 배수도 함께 보여 준다", () => {
  expect(roasVerdict(320)).toMatchObject({ tone: "good", ratio: "3.2배" });
  expect(roasVerdict(45)).toMatchObject({ tone: "bad", ratio: "0.5배" });
  expect(roasVerdict(100)).toEqual({ tone: "none", ratio: "1배", text: "광고비와 매출이 같아요" });
  expect(roasVerdict(null).tone).toBe("none");
});

import { expect, test } from "vitest";
import { formatNumberInput, numberFormatError, parseNumberInput } from "../lib/number-input";

test("쉼표가 없거나 세 자리마다 쉼표를 넣은 숫자만 숫자로 바꾼다", () => {
  expect(parseNumberInput("50000")).toBe(50000);
  expect(parseNumberInput(" 50,000 ")).toBe(50000);
  expect(parseNumberInput("1,234,567")).toBe(1234567);
  expect(parseNumberInput("12.5")).toBe(12.5);
  for (const bad of ["", "50,00", "1,5", "5,0000", ",500", "500,", "1,,000", "abc", "-1"]) expect(parseNumberInput(bad)).toBeNull();
});

test("쉼표 위치가 틀렸을 때만 안내한다", () => {
  expect(numberFormatError("50,00")).toBe("쉼표는 세 자리마다 넣어 주세요. 예: 50,000");
  expect(numberFormatError("1,5")).not.toBeNull();
  for (const ok of ["", "50000", "50,000", "abc"]) expect(numberFormatError(ok)).toBeNull();
});

test("칸에서 벗어나면 세 자리마다 쉼표를 넣고, 형식이 틀리면 그대로 둔다", () => {
  expect(formatNumberInput("50000")).toBe("50,000");
  expect(formatNumberInput("1234567.5")).toBe("1,234,567.5");
  expect(formatNumberInput("50,000")).toBe("50,000");
  expect(formatNumberInput("9223372036854775807")).toBe("9,223,372,036,854,775,807");
  for (const keep of ["", "50,00", "abc"]) expect(formatNumberInput(keep)).toBe(keep);
});

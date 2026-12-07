"use client";

import { useState } from "react";

/** 서버 갱신은 아직 수정하지 않은 입력에만 반영한다. */
export function useEditableData<T extends object>(data: T) {
  const [base, setBase] = useState(data);
  const [values, setValues] = useState(data);
  if (base !== data) {
    const next = { ...data };
    for (const key of Object.keys(values) as (keyof T)[]) {
      if (JSON.stringify(values[key]) !== JSON.stringify(base[key])) next[key] = values[key];
    }
    setBase(data);
    setValues(next);
  }
  return [values, setValues] as const;
}

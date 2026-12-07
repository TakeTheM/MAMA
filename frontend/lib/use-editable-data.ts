"use client";

import { useState } from "react";

/** 서버 갱신은 아직 수정하지 않은 입력에만 반영한다. */
export function useEditableData<T extends object>(data: T) {
  const [base, setBase] = useState(data);
  const [values, setValues] = useState(data);
  const [conflicts, setConflicts] = useState<(keyof T)[]>([]);
  if (base !== data) {
    const next = { ...data };
    const changedElsewhere: (keyof T)[] = [];
    for (const key of Object.keys(values) as (keyof T)[]) {
      if (sameValue(values[key], base[key])) continue;
      next[key] = values[key];
      if (!sameValue(values[key], data[key]) && (conflicts.includes(key) || !sameValue(base[key], data[key]))) {
        changedElsewhere.push(key);
      }
    }
    setBase(data);
    setValues(next);
    setConflicts(changedElsewhere);
  }
  return [values, setValues, conflicts.some((key) => !sameValue(values[key], data[key]))] as const;
}

function sameValue(left: unknown, right: unknown) {
  return JSON.stringify(left) === JSON.stringify(right);
}

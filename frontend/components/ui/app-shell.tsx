"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { LOGIN_PATH } from "@/lib/api/login-path";
import { AccountMenu } from "./account-menu";
import { Icon } from "./icon";
import ui from "./ui.module.css";

export type NavKey = "campaigns" | "new" | "performance";

const NAV: { key: NavKey; href: string; label: string; icon: "campaign" | "plus" | "chart" }[] = [
  { key: "campaigns", href: "/", label: "캠페인", icon: "campaign" },
  { key: "new", href: "/campaigns/new", label: "새 캠페인", icon: "plus" },
  { key: "performance", href: "/performance", label: "성과 기록", icon: "chart" },
];

/** 주소로 지금 메뉴를 고른다. 캠페인 상세 중 성과 화면은 '성과 기록'으로 본다. */
function activeNav(pathname: string): NavKey {
  if (pathname === "/campaigns/new") return "new";
  if (pathname === "/performance" || pathname.endsWith("/performance")) return "performance";
  return "campaigns";
}

function Brand() {
  return <Link href="/" className={ui.brand}><Image src="/brand/mama-logo.svg" alt="MAMA" width={99} height={36} priority /></Link>;
}

function Nav({ active }: { active: NavKey | null }) {
  return <aside className={ui.sidebar}>
    <Brand />
    <nav aria-label="주 메뉴">
      {NAV.map((item) => <Link key={item.key} href={item.href} aria-current={item.key === active ? "page" : undefined}><Icon name={item.icon} />{item.label}</Link>)}
    </nav>
  </aside>;
}
function CurrentNav() {
  const pathname = usePathname();
  // 로그인 화면에서는 메뉴를 숨긴다(눌러도 다시 로그인 화면으로 돌아오기만 한다).
  if (pathname === LOGIN_PATH) return null;
  return <Nav active={activeNav(pathname)} />;
}

/**
 * 상단바·사이드바 틀. 루트 layout에서 한 번만 그려서 화면을 옮겨도 다시 그려지지 않는다(깜빡임 방지).
 */
export function AppFrame({ children }: { children: ReactNode }) {
  return <div className={ui.shell}>
    <a className={ui.skip} href="#main">본문으로 건너뛰기</a>
    {/* 화면 어딘가가 기다리는 중이면(불러오는 중·요청 처리 중) CSS가 이 막대를 보여 준다 */}
    <div className={ui.loadingBar} aria-hidden="true" />
    <div className={ui.workspace}>
      <Suspense fallback={<Nav active={null} />}><CurrentNav /></Suspense>
      <div className={ui.mainColumn}>
        <header className={ui.topbar}>
          <span className={ui.topbarBrand}><Brand /></span>
          <Suspense fallback={null}><AccountMenu /></Suspense>
        </header>
        <main id="main" className={ui.main} tabIndex={-1}>
          <div className={ui.content}>{children}</div>
        </main>
      </div>
    </div>
  </div>;
}

/** 각 화면의 본문. 틀(AppFrame)은 layout에 있으므로 안내 띠와 내용만 그린다. */
export function AppShell({ children, notice }: { children: ReactNode; notice?: ReactNode }) {
  return <>{notice}{children}</>;
}

export function DemoNotice({ children }: { children?: ReactNode }) {
  return <div className={ui.demoBar}>
    <p><strong>데모</strong> 예시 데이터로 움직이는 화면이에요. 새로고침하면 기록이 초기화됩니다.</p>
    {children}
  </div>;
}

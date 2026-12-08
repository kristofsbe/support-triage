import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useRouterState } from "@tanstack/react-router";
import {
	BookOpen,
	FlaskConical,
	Inbox,
	ListChecks,
	LogOut,
	Monitor,
	Moon,
	Play,
	Settings,
	Sun,
	Tags,
	Thermometer,
} from "lucide-react";
import type { ReactNode } from "react";
import { toast } from "sonner";
import { keys, logout, meQuery, playDemo, reviewQuery, settingsQuery } from "#/api/queries";
import type { MeResponse } from "#/api/types";
import { Button } from "#/components/ui/button";
import {
	DropdownMenu,
	DropdownMenuContent,
	DropdownMenuRadioGroup,
	DropdownMenuRadioItem,
	DropdownMenuTrigger,
} from "#/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "#/components/ui/tooltip";
import { useLiveStatus } from "#/hooks/use-live-updates";
import { type ThemePreference, useTheme } from "#/hooks/use-theme";
import { cn } from "#/lib/utils";

const NAV = [
	{ to: "/", label: "Inbox", icon: Inbox },
	{ to: "/review", label: "Review", icon: ListChecks },
	{ to: "/kb", label: "Knowledge base", icon: BookOpen },
	{ to: "/evals", label: "Evals", icon: FlaskConical },
	{ to: "/labels", label: "Labels", icon: Tags },
	{ to: "/settings", label: "Settings", icon: Settings },
] as const;

const TITLES: [RegExp, string][] = [
	[/^\/$/, "Inbox"],
	[/^\/review/, "Review queue"],
	[/^\/tickets\//, "Ticket"],
	[/^\/kb/, "Knowledge base"],
	[/^\/evals/, "Evals"],
	[/^\/labels/, "Eval labels"],
	[/^\/settings/, "Settings"],
];

function ReviewCount() {
	const { data } = useQuery(reviewQuery());
	if (!data?.total) return null;
	return (
		<span
			data-testid="review-count"
			className="ml-auto rounded-full bg-amber-500/15 px-1.5 py-px font-mono text-[11px] font-semibold text-amber-700 tabular-nums dark:text-amber-300"
		>
			{data.total}
		</span>
	);
}

function LiveDot() {
	const status = useLiveStatus();
	const label = status === "live" ? "Live" : status === "connecting" ? "Connecting…" : "Offline";
	return (
		<span
			className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"
			data-testid="live-status"
		>
			<span
				className={cn(
					"size-1.5 rounded-full",
					status === "live" && "bg-emerald-500 animate-pulse-dot",
					status === "connecting" && "bg-amber-500",
					status === "offline" && "bg-red-500",
				)}
			/>
			{label}
		</span>
	);
}

function ThemeToggle() {
	const { preference, resolved, setPreference } = useTheme();
	const Icon = preference === "system" ? Monitor : resolved === "dark" ? Moon : Sun;
	return (
		<DropdownMenu>
			<DropdownMenuTrigger asChild>
				<Button variant="ghost" size="icon" className="size-8" aria-label="Theme">
					<Icon className="size-4" />
				</Button>
			</DropdownMenuTrigger>
			<DropdownMenuContent align="end">
				<DropdownMenuRadioGroup value={preference} onValueChange={(v) => setPreference(v as ThemePreference)}>
					<DropdownMenuRadioItem value="light">Light</DropdownMenuRadioItem>
					<DropdownMenuRadioItem value="dark">Dark</DropdownMenuRadioItem>
					<DropdownMenuRadioItem value="system">System</DropdownMenuRadioItem>
				</DropdownMenuRadioGroup>
			</DropdownMenuContent>
		</DropdownMenu>
	);
}

function SignOutButton() {
	const qc = useQueryClient();
	const { data: me } = useQuery(meQuery());
	const m = useMutation({
		mutationFn: logout,
		onSuccess: () => {
			// Drop cached data from the session, then flip the gate to the login page.
			qc.removeQueries({ predicate: (q) => q.queryKey[0] !== keys.me[0] });
			qc.setQueryData<MeResponse>(keys.me, (prev) => ({ auth_enabled: true, ...prev, authenticated: false }));
			void qc.invalidateQueries({ queryKey: keys.me });
		},
		onError: (e) => toast.error("Sign out failed", { description: e.message }),
	});
	if (!me?.auth_enabled) return null;
	return (
		<Tooltip>
			<TooltipTrigger asChild>
				<Button
					variant="ghost"
					size="icon"
					className="size-8"
					aria-label="Sign out"
					onClick={() => m.mutate()}
					disabled={m.isPending}
					data-testid="sign-out"
				>
					<LogOut className="size-4" />
				</Button>
			</TooltipTrigger>
			<TooltipContent>Sign out</TooltipContent>
		</Tooltip>
	);
}

const MODE_STYLE: Record<string, string> = {
	fake: "border-zinc-500/30 bg-zinc-500/10 text-zinc-700 dark:text-zinc-300",
	replay: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300",
	record: "border-violet-500/30 bg-violet-500/10 text-violet-700 dark:text-violet-300",
	live: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
};

const MODE_HELP: Record<string, string> = {
	fake: "Deterministic fake LLM (keyword rules). No API calls, no cost.",
	replay: "Replaying recorded LLM responses from cassettes.",
	record: "Live LLM calls, recorded to cassettes.",
	live: "Live LLM calls.",
};

function ModeBadge() {
	const { data } = useQuery(settingsQuery());
	if (!data) return null;
	return (
		<Tooltip>
			<TooltipTrigger asChild>
				<span
					data-testid="llm-mode"
					className={cn(
						"inline-flex h-6 items-center gap-1.5 rounded-md border px-2 font-mono text-[11px] font-medium uppercase tracking-wide",
						MODE_STYLE[data.llm_mode] ?? MODE_STYLE.fake,
					)}
				>
					LLM · {data.llm_mode}
				</span>
			</TooltipTrigger>
			<TooltipContent>{MODE_HELP[data.llm_mode] ?? data.llm_mode}</TooltipContent>
		</Tooltip>
	);
}

function PlayDemoButton() {
	const { data } = useQuery(settingsQuery());
	const m = useMutation({
		mutationFn: playDemo,
		onSuccess: (r) =>
			toast.success(`Playing ${r.scheduled} demo emails`, {
				description: `One every ${r.interval_s} s — watch them get triaged live.`,
			}),
		onError: (e) => toast.error("Could not start demo", { description: e.message }),
	});
	if (!data?.demo_mode) return null;
	return (
		<Button
			size="sm"
			onClick={() => m.mutate()}
			disabled={m.isPending}
			data-testid="play-demo"
			className="h-8"
		>
			<Play className="size-3.5 fill-current" />
			Play demo
		</Button>
	);
}

export function AppShell({ children }: { children: ReactNode }) {
	const pathname = useRouterState({ select: (s) => s.location.pathname });
	const title = TITLES.find(([re]) => re.test(pathname))?.[1] ?? "";
	return (
		<div className="flex h-dvh overflow-hidden">
			<aside className="flex w-56 shrink-0 flex-col border-r bg-sidebar text-sidebar-foreground">
				<div className="flex h-12 items-center gap-2 border-b border-sidebar-border px-4">
					<span className="grid size-6 place-items-center rounded-md bg-primary text-primary-foreground">
						<Thermometer className="size-3.5" />
					</span>
					<div className="leading-tight">
						<div className="text-[13px] font-semibold text-foreground">Calora</div>
						<div className="text-[10.5px] text-muted-foreground">Support triage</div>
					</div>
				</div>
				<nav className="flex flex-col gap-0.5 p-2">
					{NAV.map(({ to, label, icon: Icon }) => (
						<Link
							key={to}
							to={to}
							activeOptions={{ exact: to === "/" }}
							className="flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] font-medium text-sidebar-foreground/80 transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground data-[status=active]:bg-sidebar-accent data-[status=active]:text-sidebar-accent-foreground"
						>
							<Icon className="size-4 opacity-80" />
							{label}
							{to === "/review" && <ReviewCount />}
						</Link>
					))}
				</nav>
				<div className="mt-auto flex items-center justify-between border-t border-sidebar-border px-3 py-2">
					<LiveDot />
					<div className="flex items-center">
						<SignOutButton />
						<ThemeToggle />
					</div>
				</div>
			</aside>
			<div className="flex min-w-0 flex-1 flex-col">
				<header className="flex h-12 shrink-0 items-center gap-3 border-b px-5">
					<h1 className="text-sm font-semibold">{title}</h1>
					<div className="ml-auto flex items-center gap-2">
						<ModeBadge />
						<PlayDemoButton />
					</div>
				</header>
				<main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
			</div>
		</div>
	);
}

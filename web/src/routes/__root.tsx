import { type QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { createRootRouteWithContext, HeadContent, Outlet, Scripts } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { meQuery } from "#/api/queries";
import { AppShell } from "#/components/app-shell";
import { LoginPage } from "#/components/login-page";
import { Toaster } from "#/components/ui/sonner";
import { TooltipProvider } from "#/components/ui/tooltip";
import { LiveUpdatesProvider } from "#/hooks/use-live-updates";
import { ThemeProvider, themeInitScript } from "#/hooks/use-theme";
import appCss from "../styles.css?url";

interface RouterContext {
	queryClient: QueryClient;
}

export const Route = createRootRouteWithContext<RouterContext>()({
	head: () => ({
		meta: [
			{ charSet: "utf-8" },
			{ name: "viewport", content: "width=device-width, initial-scale=1" },
			{ title: "Calora · Support triage" },
			{ name: "description", content: "AI support-ticket triage for Calora Services" },
		],
		links: [
			{ rel: "stylesheet", href: appCss },
			{
				rel: "icon",
				href: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='7' fill='%23e8742c'/><path d='M16 7v12' stroke='white' stroke-width='3' stroke-linecap='round'/><circle cx='16' cy='21.5' r='4' fill='white'/></svg>",
			},
		],
		scripts: [{ children: themeInitScript }],
	}),
	shellComponent: RootDocument,
	component: RootComponent,
	notFoundComponent: () => (
		<div className="p-10 text-center text-sm text-muted-foreground">Page not found.</div>
	),
});

function RootDocument({ children }: { children: ReactNode }) {
	return (
		<html lang="en" suppressHydrationWarning>
			<head>
				<HeadContent />
			</head>
			<body>
				{children}
				<Scripts />
			</body>
		</html>
	);
}

function AuthGate() {
	const { data, isPending, error } = useQuery(meQuery());
	if (isPending) return <div className="h-dvh" />;
	if (error)
		return (
			<div className="grid h-dvh place-items-center p-6 text-center">
				<div className="space-y-2">
					<p className="font-medium">Can't reach the triage API</p>
					<p className="text-sm text-muted-foreground">
						{error.message}. Is the backend running on port 8100?
					</p>
				</div>
			</div>
		);
	if (data.auth_enabled && !data.authenticated) return <LoginPage />;
	return (
		<LiveUpdatesProvider>
			<AppShell>
				<Outlet />
			</AppShell>
		</LiveUpdatesProvider>
	);
}

function RootComponent() {
	const { queryClient } = Route.useRouteContext();
	return (
		<QueryClientProvider client={queryClient}>
			<ThemeProvider>
				<TooltipProvider delayDuration={300}>
					<AuthGate />
					<Toaster position="bottom-right" />
				</TooltipProvider>
			</ThemeProvider>
		</QueryClientProvider>
	);
}

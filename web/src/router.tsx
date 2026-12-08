import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { createRouter } from "@tanstack/react-router";
import { ApiError } from "#/api/client";
import { keys } from "#/api/queries";
import { routeTree } from "./routeTree.gen";

function makeQueryClient() {
	const onError = (error: unknown) => {
		// Session expired / auth turned on: re-check /auth/me so the login screen shows.
		if (error instanceof ApiError && error.status === 401) void qc.invalidateQueries({ queryKey: keys.me });
	};
	const qc: QueryClient = new QueryClient({
		queryCache: new QueryCache({ onError }),
		mutationCache: new MutationCache({ onError }),
		defaultOptions: {
			queries: {
				staleTime: 5_000,
				refetchOnWindowFocus: true,
				retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
			},
		},
	});
	return qc;
}

export function getRouter() {
	const queryClient = makeQueryClient();
	return createRouter({
		routeTree,
		context: { queryClient },
		scrollRestoration: true,
		defaultPreload: "intent",
		defaultPreloadStaleTime: 0,
	});
}

declare module "@tanstack/react-router" {
	interface Register {
		router: ReturnType<typeof getRouter>;
	}
}

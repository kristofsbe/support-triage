import createClient from "openapi-fetch";
import { API_URL } from "#/lib/env";
import type { paths } from "./schema";

export const api = createClient<paths>({ baseUrl: API_URL, credentials: "include" });

export class ApiError extends Error {
	constructor(
		readonly status: number,
		message: string,
	) {
		super(message);
		this.name = "ApiError";
	}
}

function detailOf(error: unknown): string {
	if (error && typeof error === "object" && "detail" in error) {
		const d = (error as { detail: unknown }).detail;
		if (typeof d === "string") return d;
		if (Array.isArray(d)) return d.map((x) => (x as { msg?: string }).msg ?? String(x)).join("; ");
	}
	return "Request failed";
}

/** Unwrap an openapi-fetch result: return data or throw an ApiError with the FastAPI `detail`. */
export async function unwrap<T>(
	promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
	const { data, error, response } = await promise;
	if (error !== undefined || !response.ok) {
		throw new ApiError(response.status, detailOf(error));
	}
	return data as T;
}

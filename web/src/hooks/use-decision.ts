import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { decide, keys } from "#/api/queries";

export type DecisionAction = "approve" | "edit" | "reject";

export const REVIEWABLE = new Set(["awaiting_review", "escalated"]);

const VERB: Record<DecisionAction, string> = {
	approve: "Approved — sending reply",
	edit: "Edited reply queued for sending",
	reject: "Rejected — no reply will be sent",
};

/** POST /v1/tickets/{id}/decision. The worker resumes the parked workflow; SSE brings the new status. */
export function useDecision(opts: { onSuccess?: (id: string, action: DecisionAction) => void } = {}) {
	const qc = useQueryClient();
	return useMutation({
		mutationFn: (v: { id: string; action: DecisionAction; reply?: string; label?: string }) =>
			decide(v.id, { action: v.action, reply: v.reply ?? null }),
		onSuccess: (_res, v) => {
			toast.success(VERB[v.action], { description: v.label });
			void qc.invalidateQueries({ queryKey: keys.ticket(v.id) });
			void qc.invalidateQueries({ queryKey: keys.review });
			void qc.invalidateQueries({ queryKey: keys.tickets });
			opts.onSuccess?.(v.id, v.action);
		},
		onError: (e) => toast.error("Decision failed", { description: e.message }),
	});
}

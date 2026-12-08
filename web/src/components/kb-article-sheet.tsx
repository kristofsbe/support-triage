import { useQuery } from "@tanstack/react-query";
import { BookOpen } from "lucide-react";
import { kbArticleQuery } from "#/api/queries";
import { LanguagePill } from "#/components/badges";
import { Markdown } from "#/components/markdown";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "#/components/ui/sheet";
import { Skeleton } from "#/components/ui/skeleton";

export function KbArticleSheet({ articleId, onClose }: { articleId: string | null; onClose: () => void }) {
	const { data, isPending, error } = useQuery({
		...kbArticleQuery(articleId ?? ""),
		enabled: !!articleId,
	});
	return (
		<Sheet open={!!articleId} onOpenChange={(o) => !o && onClose()}>
			<SheetContent className="w-full gap-0 sm:max-w-xl" data-testid="kb-sheet">
				<SheetHeader className="border-b">
					<div className="flex items-center gap-2 text-muted-foreground">
						<BookOpen className="size-4" />
						<span className="font-mono text-xs">{articleId}</span>
						{data && <LanguagePill language={data.lang} />}
					</div>
					<SheetTitle className="text-base">{data?.title ?? (isPending ? "Loading…" : "Article")}</SheetTitle>
					<SheetDescription className="flex flex-wrap gap-1">
						{data?.tags.map((t) => (
							<span key={t} className="rounded bg-muted px-1.5 py-0.5 text-[11px]">
								{t}
							</span>
						))}
					</SheetDescription>
				</SheetHeader>
				<div className="flex-1 overflow-y-auto p-4">
					{isPending && (
						<div className="space-y-2">
							<Skeleton className="h-4 w-3/4" />
							<Skeleton className="h-4 w-full" />
							<Skeleton className="h-4 w-5/6" />
						</div>
					)}
					{error && <p className="text-destructive text-sm">Could not load article: {error.message}</p>}
					{data && (
						<article>
							<Markdown source={data.body} />
						</article>
					)}
				</div>
			</SheetContent>
		</Sheet>
	);
}

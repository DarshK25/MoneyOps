export function SkeletonBox({ className = "" }) {
    return <div className={`animate-pulse rounded-lg bg-[#222222] ${className}`} />;
}

export function DashboardSkeleton() {
    return (
        <div className="flex flex-col gap-6">
            <div className="flex items-center justify-between">
                <div className="space-y-2">
                    <SkeletonBox className="h-8 w-56" />
                    <SkeletonBox className="h-4 w-72" />
                </div>
                <SkeletonBox className="h-9 w-28" />
            </div>
            <div className="grid gap-4 md:grid-cols-4">
                {[...Array(4)].map((_, i) => (
                    <div key={i} className="mo-stat-card space-y-3">
                        <SkeletonBox className="h-3.5 w-24" />
                        <SkeletonBox className="h-8 w-32" />
                        <SkeletonBox className="h-3 w-20" />
                    </div>
                ))}
            </div>
            <div className="grid gap-6 lg:grid-cols-2">
                {[...Array(2)].map((_, i) => (
                    <div key={i} className="mo-card space-y-4">
                        <SkeletonBox className="h-5 w-44" />
                        <SkeletonBox className="h-56 w-full rounded-xl" />
                    </div>
                ))}
            </div>
        </div>
    );
}

export function CardGridSkeleton({ count = 6 }) {
    return (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {[...Array(count)].map((_, i) => (
                <div key={i} className="mo-card space-y-4 animate-pulse">
                    <div className="flex items-center justify-between">
                        <SkeletonBox className="h-10 w-10 rounded-full" />
                        <SkeletonBox className="h-5 w-16 rounded-full" />
                    </div>
                    <SkeletonBox className="h-5 w-44" />
                    <SkeletonBox className="h-4 w-52" />
                    <SkeletonBox className="h-3.5 w-32" />
                    <div className="pt-4 border-t border-[#222222] flex justify-between">
                        <SkeletonBox className="h-3.5 w-20" />
                        <SkeletonBox className="h-4 w-4" />
                    </div>
                </div>
            ))}
        </div>
    );
}

export function TablePageSkeleton({ rows = 6 }) {
    return (
        <div className="space-y-3 py-2">
            {[...Array(rows)].map((_, i) => (
                <div key={i} className="flex items-center justify-between gap-4 rounded-xl border border-[#1E1E1E] bg-[#121212] px-4 py-3 animate-pulse">
                    <SkeletonBox className="h-4 w-16" />
                    <SkeletonBox className="h-4 w-56 flex-1" />
                    <SkeletonBox className="h-5 w-24 rounded-md" />
                    <SkeletonBox className="h-4 w-32 hidden md:block" />
                    <SkeletonBox className="h-4 w-20" />
                </div>
            ))}
        </div>
    );
}

export function CashflowSkeleton() {
    return (
        <div className="flex flex-col gap-6">
            <div className="space-y-2">
                <SkeletonBox className="h-8 w-44" />
                <SkeletonBox className="h-4 w-64" />
            </div>
            <div className="grid gap-4 md:grid-cols-3">
                {[...Array(3)].map((_, i) => (
                    <div key={i} className="mo-card space-y-3 animate-pulse">
                        <SkeletonBox className="h-4 w-28" />
                        <SkeletonBox className="h-8 w-36" />
                        <div className="grid grid-cols-2 gap-2 pt-2">
                            <SkeletonBox className="h-4 w-20" />
                            <SkeletonBox className="h-4 w-20" />
                        </div>
                    </div>
                ))}
            </div>
            <div className="grid gap-6 lg:grid-cols-2">
                <div className="mo-card space-y-4">
                    <SkeletonBox className="h-5 w-40" />
                    <SkeletonBox className="h-52 w-full rounded-xl" />
                </div>
                <div className="mo-card space-y-3">
                    <SkeletonBox className="h-5 w-44" />
                    {[...Array(4)].map((_, i) => (
                        <SkeletonBox key={i} className="h-14 w-full rounded-xl" />
                    ))}
                </div>
            </div>
        </div>
    );
}

export function MarketResearchSkeleton() {
    return (
        <div className="flex flex-col gap-6">
            <div className="flex items-center justify-between">
                <div className="flex items-center gap-4">
                    <SkeletonBox className="h-12 w-12 rounded-xl" />
                    <div className="space-y-2">
                        <SkeletonBox className="h-7 w-64" />
                        <SkeletonBox className="h-4 w-80" />
                    </div>
                </div>
                <SkeletonBox className="h-9 w-24" />
            </div>
            <div className="grid gap-4 xl:grid-cols-[1.2fr,0.8fr]">
                <div className="mo-card space-y-3">
                    <SkeletonBox className="h-5 w-56" />
                    {[...Array(3)].map((_, i) => (
                        <SkeletonBox key={i} className="h-24 w-full rounded-xl" />
                    ))}
                </div>
                <div className="mo-card space-y-3">
                    <SkeletonBox className="h-5 w-40" />
                    {[...Array(3)].map((_, i) => (
                        <SkeletonBox key={i} className="h-16 w-full rounded-xl" />
                    ))}
                </div>
            </div>
            <div className="mo-card space-y-3">
                <SkeletonBox className="h-5 w-52" />
                <div className="grid gap-3 lg:grid-cols-2">
                    {[...Array(4)].map((_, i) => (
                        <SkeletonBox key={i} className="h-28 w-full rounded-xl" />
                    ))}
                </div>
            </div>
        </div>
    );
}

export function DetailPageSkeleton() {
    return (
        <div className="flex flex-col gap-6">
            <div className="flex items-center justify-between">
                <div className="space-y-2">
                    <SkeletonBox className="h-8 w-52" />
                    <SkeletonBox className="h-4 w-72" />
                </div>
                <SkeletonBox className="h-9 w-28" />
            </div>
            <div className="grid gap-4 md:grid-cols-3">
                {[...Array(3)].map((_, i) => (
                    <div key={i} className="mo-card space-y-3">
                        <SkeletonBox className="h-4 w-24" />
                        <SkeletonBox className="h-7 w-32" />
                    </div>
                ))}
            </div>
            <div className="mo-card space-y-3">
                <SkeletonBox className="h-5 w-44" />
                <TablePageSkeleton rows={5} />
            </div>
        </div>
    );
}

export function ChatWorkspaceSkeleton() {
    return (
        <div className="flex h-screen bg-[#0B0B0B] text-white">
            <div className="hidden md:flex w-[320px] flex-col border-r border-[#2A2A2A] bg-[#111111] p-4 space-y-3">
                <SkeletonBox className="h-8 w-44" />
                {[...Array(5)].map((_, i) => (
                    <SkeletonBox key={i} className="h-20 w-full rounded-xl" />
                ))}
            </div>
            <div className="flex-1 flex flex-col justify-between p-6">
                <SkeletonBox className="h-12 w-full rounded-xl" />
                <div className="space-y-4 max-w-3xl mx-auto w-full my-auto">
                    <SkeletonBox className="h-16 w-2/3 ml-auto rounded-2xl" />
                    <SkeletonBox className="h-32 w-5/6 rounded-2xl" />
                    <SkeletonBox className="h-24 w-3/4 rounded-2xl" />
                </div>
                <SkeletonBox className="h-24 w-full max-w-4xl mx-auto rounded-3xl" />
            </div>
        </div>
    );
}

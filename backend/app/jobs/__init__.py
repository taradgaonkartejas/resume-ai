"""Job discovery adapters and helpers (DESIGN-JOBS.md §3).

Two deliberately separate interfaces, so a source can implement one without
pretending the other (the §3 insight: the best apply surface is rarely the
one you found the job on):

    SearchAdapter.search(profile, cursor) -> list[RawPosting]   (Part 3/4)
    ApplyAdapter  (capabilities/prepare/submit)                  (Part 5/6)
"""

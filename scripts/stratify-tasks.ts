/** Interleave categories in first-seen order, preserving order within each category. */
export function stratifyTasks<T extends { category: string }>(tasks: T[]): T[] {
  const groups = new Map<string, T[]>()
  for (const task of tasks) {
    const group = groups.get(task.category) ?? []
    group.push(task)
    groups.set(task.category, group)
  }
  const ordered: T[] = []
  for (let i = 0; ordered.length < tasks.length; i++) {
    for (const group of groups.values()) {
      if (i < group.length) ordered.push(group[i])
    }
  }
  return ordered
}

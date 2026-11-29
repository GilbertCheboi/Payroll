package com.agrieldo.payroll.workforce

/** Serializes scope transitions with the final side effects of asynchronous push work. */
internal class PushScopeCoordinator(
  initialScope: String?,
  private val persistScope: (String?) -> Unit,
  private val clearNotifications: () -> Unit,
) {
  internal data class Snapshot(val scope: String, val generation: Long)

  private var activeScope = initialScope
  private var generation = 0L

  @Synchronized fun snapshot(): Snapshot? = activeScope?.let { Snapshot(it, generation) }

  @Synchronized fun setScope(scope: String?, afterUpdate: () -> Unit = {}) {
    val changed = activeScope != scope || scope == null
    // Invalidate old work even if persistence fails and the caller needs to retry.
    if (changed) generation += 1
    persistScope(scope)
    activeScope = scope
    if (changed) clearNotifications()
    afterUpdate()
  }

  @Synchronized fun withCurrent(snapshot: Snapshot, action: () -> Unit): Boolean {
    if (snapshot.scope != activeScope || snapshot.generation != generation) return false
    action()
    return true
  }
}

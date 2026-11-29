package com.agrieldo.payroll.workforce

internal data class SafePushPayload(val notificationId: String, val category: String) {
  fun data(): Map<String, String> = mapOf("notification_id" to notificationId, "category" to category)
  fun deepLink() = "agrieldopayroll://notifications/$notificationId?category=$category"
  companion object {
    private val idPattern = Regex("[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
    private val categories = setOf("attendance", "leave", "expense", "payroll", "system")
    fun parse(data: Map<String, String>): SafePushPayload? {
      val id = data["notification_id"] ?: return null
      val category = data["category"] ?: return null
      if (!idPattern.matches(id) || category !in categories) return null
      return SafePushPayload(id.lowercase(), category)
    }
  }
}

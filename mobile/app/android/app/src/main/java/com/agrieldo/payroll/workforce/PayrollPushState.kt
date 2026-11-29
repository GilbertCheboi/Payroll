package com.agrieldo.payroll.workforce

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import java.lang.ref.WeakReference

internal object PayrollPushState {
  const val CHANNEL_ID = "payroll-workforce-v1"
  @Volatile var module: WeakReference<PayrollPushModule> = WeakReference(null)
  @Volatile var foreground = false
  private var scopeCoordinator: PushScopeCoordinator? = null

  @Synchronized private fun coordinator(context: Context): PushScopeCoordinator {
    return scopeCoordinator ?: run {
      val appContext = context.applicationContext
      val preferences = appContext.getSharedPreferences("workforce-push-v1", 0)
      PushScopeCoordinator(
        preferences.getString("active_scope", null),
        persistScope = { scope ->
          val saved = preferences.edit().apply {
            if (scope == null) remove("active_scope") else putString("active_scope", scope)
          }.commit()
          if (!saved) throw IllegalStateException("Could not retain push context.")
        },
        clearNotifications = { appContext.getSystemService(NotificationManager::class.java).cancelAll() },
      ).also { scopeCoordinator = it }
    }
  }

  fun snapshot(context: Context): PushScopeCoordinator.Snapshot? = coordinator(context).snapshot()
  fun scope(context: Context): String? = snapshot(context)?.scope
  fun withCurrent(context: Context, snapshot: PushScopeCoordinator.Snapshot, action: () -> Unit): Boolean =
    coordinator(context).withCurrent(snapshot, action)

  fun setScope(context: Context, scope: String?) {
    coordinator(context).setScope(scope) {
      if (scope == null && firebase(context) != null) FirebaseMessaging.getInstance().isAutoInitEnabled = false
    }
  }
  fun firebase(context: Context): FirebaseApp? = try {
    FirebaseApp.getApps(context).firstOrNull { it.name == FirebaseApp.DEFAULT_APP_NAME } ?: FirebaseApp.initializeApp(context)
  } catch (_: Exception) { null }
  fun channel(context: Context) {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      context.getSystemService(NotificationManager::class.java).createNotificationChannel(
        NotificationChannel(CHANNEL_ID, "Workforce updates", NotificationManager.IMPORTANCE_DEFAULT).apply {
          description = "Private workforce updates. Open the app to view details."
          lockscreenVisibility = android.app.Notification.VISIBILITY_PRIVATE
        }
      )
    }
  }
}

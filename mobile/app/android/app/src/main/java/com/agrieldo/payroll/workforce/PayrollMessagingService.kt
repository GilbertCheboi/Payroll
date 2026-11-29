package com.agrieldo.payroll.workforce

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import com.agrieldo.payroll.MainActivity
import com.agrieldo.payroll.R
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

class PayrollMessagingService : FirebaseMessagingService() {
  override fun onNewToken(token: String) {
    // Firebase retains the current token. JS also calls getToken after each authenticated start.
    PayrollPushState.module.get()?.emitToken(token)
  }

  override fun onMessageReceived(message: RemoteMessage) {
    val scope = PayrollPushState.snapshot(this) ?: return
    val payload = SafePushPayload.parse(message.data) ?: return
    var emitted = false
    if (!PayrollPushState.withCurrent(this, scope) {
      emitted = PayrollPushState.module.get()?.emitMessage(payload) == true
    } || emitted) return
    val manager = getSystemService(NotificationManager::class.java)
    if (!manager.areNotificationsEnabled() || (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)) return
    PayrollPushState.channel(this)
    val intent = Intent(this, MainActivity::class.java).apply {
      action = Intent.ACTION_VIEW
      data = Uri.parse(payload.deepLink())
      flags = Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
    }
    val pending = PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, PayrollPushState.CHANNEL_ID) else Notification.Builder(this)
    val notification = builder.setSmallIcon(R.drawable.ic_workforce_notification)
      .setContentTitle("Agrieldo Payroll")
      .setContentText("You have a workforce update. Open the app to view it.")
      .setVisibility(Notification.VISIBILITY_PRIVATE)
      .setAutoCancel(true).setContentIntent(pending).build()
    PayrollPushState.withCurrent(this, scope) {
      try { manager.notify(payload.notificationId, 0, notification) }
      catch (_: SecurityException) { /* Permission may change during delivery. */ }
    }
  }
}

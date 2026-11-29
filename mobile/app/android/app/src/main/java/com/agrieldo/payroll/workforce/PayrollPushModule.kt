package com.agrieldo.payroll.workforce

import android.Manifest
import android.app.NotificationManager
import android.content.pm.PackageManager
import android.os.Build
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.LifecycleEventListener
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.UiThreadUtil
import com.facebook.react.modules.core.DeviceEventManagerModule
import com.facebook.react.modules.core.PermissionAwareActivity
import com.facebook.react.modules.core.PermissionListener
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailabilityLight
import com.google.firebase.messaging.FirebaseMessaging
import java.lang.ref.WeakReference

class PayrollPushModule(private val context: ReactApplicationContext) : ReactContextBaseJavaModule(context), LifecycleEventListener {
  private var permissionPromise: Promise? = null
  @Volatile private var listenerCount = 0
  override fun getName() = "PayrollPush"
  override fun initialize() {
    super.initialize()
    PayrollPushState.module = WeakReference(this)
    context.addLifecycleEventListener(this)
    PayrollPushState.channel(context)
  }

  private fun allowed(): Boolean = context.getSystemService(NotificationManager::class.java).areNotificationsEnabled() &&
    (Build.VERSION.SDK_INT < 33 || context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)

  @ReactMethod fun getReadiness(promise: Promise) {
    val app = PayrollPushState.firebase(context)
    val playServices = GoogleApiAvailabilityLight.getInstance().isGooglePlayServicesAvailable(context) == ConnectionResult.SUCCESS
    promise.resolve(Arguments.createMap().apply {
      putBoolean("configured", app != null)
      putBoolean("play_services_available", playServices)
      putBoolean("permission_granted", allowed())
      putBoolean("scope_active", PayrollPushState.scope(context) != null)
      putString("status", when { app == null -> "unconfigured"; !playServices -> "play_services_unavailable"; !allowed() -> "permission_required"; else -> "ready" })
    })
  }

  @ReactMethod fun requestPermission(promise: Promise) {
    UiThreadUtil.runOnUiThread {
      if (Build.VERSION.SDK_INT < 33 || allowed()) { promise.resolve(allowed()); return@runOnUiThread }
      if (permissionPromise != null) { promise.reject("E_PUSH_PERMISSION_PENDING", "A notification permission request is already open."); return@runOnUiThread }
      val activity = context.currentActivity as? PermissionAwareActivity
      if (activity == null) { promise.reject("E_PUSH_ACTIVITY", "Open the app to enable notifications."); return@runOnUiThread }
      permissionPromise = promise
      try {
        activity.requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 7391, PermissionListener { code, _, _ ->
          if (code != 7391) false else {
            permissionPromise?.resolve(allowed()); permissionPromise = null; true
          }
        })
      } catch (_: Exception) {
        permissionPromise = null
        promise.reject("E_PUSH_PERMISSION", "Notification permission could not be requested.")
      }
    }
  }

  @ReactMethod fun setActiveScope(accountId: String?, organizationId: String?, promise: Promise) {
    try {
      val scope = DeviceScope.fromIds(accountId, organizationId).aliasPrefix
      PayrollPushState.setScope(context, scope)
      promise.resolve(null)
    } catch (_: IllegalArgumentException) { promise.reject("E_PUSH_INPUT", "Invalid account or organization scope.") }
      catch (_: Exception) { promise.reject("E_PUSH_STATE", "Push context could not be saved.") }
  }

  @ReactMethod fun clearActiveScope(promise: Promise) {
    try {
      PayrollPushState.setScope(context, null)
      promise.resolve(null)
    } catch (_: Exception) { promise.reject("E_PUSH_STATE", "Push context could not be cleared.") }
  }

  @ReactMethod fun getToken(promise: Promise) {
    val requestedScope = PayrollPushState.snapshot(context)
    if (requestedScope == null) { promise.reject("E_PUSH_SCOPE", "Select an account and organization before registering notifications."); return }
    if (PayrollPushState.firebase(context) == null) { promise.reject("E_PUSH_UNCONFIGURED", "Notifications are not configured in this build."); return }
    if (GoogleApiAvailabilityLight.getInstance().isGooglePlayServicesAvailable(context) != ConnectionResult.SUCCESS) {
      promise.reject("E_PUSH_PLAY_SERVICES", "Google Play services are required for push notifications."); return
    }
    try {
      val started = PayrollPushState.withCurrent(context, requestedScope) {
        FirebaseMessaging.getInstance().apply {
          isAutoInitEnabled = true
          token.addOnCompleteListener { task ->
            val completed = PayrollPushState.withCurrent(context, requestedScope) {
              if (task.isSuccessful) promise.resolve(task.result)
              else promise.reject("E_PUSH_TOKEN", "The push token is unavailable. Try again later.")
            }
            if (!completed) promise.reject("E_PUSH_SCOPE_CHANGED", "The account or organization changed.")
          }
        }
      }
      if (!started) promise.reject("E_PUSH_SCOPE_CHANGED", "The account or organization changed.")
    } catch (_: Exception) { promise.reject("E_PUSH_TOKEN", "The push token is unavailable. Try again later.") }
  }

  @ReactMethod fun deleteToken(promise: Promise) {
    try {
      PayrollPushState.setScope(context, null)
      if (PayrollPushState.firebase(context) == null) { promise.resolve(null); return }
      FirebaseMessaging.getInstance().apply {
        deleteToken().addOnCompleteListener { task ->
          if (task.isSuccessful) promise.resolve(null) else promise.reject("E_PUSH_TOKEN", "The push token could not be deleted. Retry when online.")
        }
      }
    } catch (_: Exception) { promise.reject("E_PUSH_TOKEN", "The push token could not be deleted. Retry when online.") }
  }

  @ReactMethod fun addListener(eventName: String) { listenerCount += 1 }
  @ReactMethod fun removeListeners(count: Double) { listenerCount = (listenerCount - count.toInt()).coerceAtLeast(0) }
  internal fun emitToken(token: String) {
    if (token.isBlank() || token.length > 4096) return
    val scope = PayrollPushState.snapshot(context) ?: return
    PayrollPushState.withCurrent(context, scope) {
      emit("PayrollPushToken", mapOf("token" to token))
    }
  }
  internal fun emitMessage(payload: SafePushPayload): Boolean {
    if (!PayrollPushState.foreground || PayrollPushState.scope(context) == null) return false
    return emit("PayrollPushMessage", payload.data())
  }
  private fun emit(event: String, values: Map<String, String>): Boolean {
    if (listenerCount == 0 || !context.hasActiveReactInstance()) return false
    val data = Arguments.createMap().apply { values.forEach { (key, value) -> putString(key, value) } }
    return try {
      context.getJSModule(DeviceEventManagerModule.RCTDeviceEventEmitter::class.java).emit(event, data)
      true
    } catch (_: Exception) { false }
  }

  override fun onHostResume() { PayrollPushState.foreground = true }
  override fun onHostPause() { PayrollPushState.foreground = false }
  override fun onHostDestroy() {
    PayrollPushState.foreground = false
    permissionPromise?.reject("E_PUSH_ACTIVITY", "The app closed before permission was granted.")
    permissionPromise = null
  }
  override fun invalidate() {
    context.removeLifecycleEventListener(this)
    if (PayrollPushState.module.get() === this) { PayrollPushState.module.clear(); PayrollPushState.foreground = false }
    onHostDestroy()
    super.invalidate()
  }
}

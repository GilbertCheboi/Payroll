package com.agrieldo.payroll.workforce

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.util.Base64
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.WritableMap
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.spec.ECGenParameterSpec
import java.util.UUID
import java.util.concurrent.Executors

class AttendanceDeviceModule(context: ReactApplicationContext) : ReactContextBaseJavaModule(context) {
  private val executor = Executors.newSingleThreadExecutor()
  private val preferences = context.getSharedPreferences("attendance-key-aliases-v1", 0)
  override fun getName() = "AttendanceDevice"

  private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
  private fun run(promise: Promise, action: () -> Any?) {
    if (executor.isShutdown) { promise.reject("E_DEVICE_UNAVAILABLE", "Attendance signing is unavailable."); return }
    executor.execute {
      try { promise.resolve(action()) }
      catch (error: IllegalArgumentException) { promise.reject("E_DEVICE_INPUT", error.message) }
      catch (_: MissingKeyException) { promise.reject("E_DEVICE_KEY_MISSING", "The attendance key is unavailable. Register a replacement phone key.") }
      catch (_: KeyLimitException) { promise.reject("E_DEVICE_KEY_LIMIT", "The local replacement key limit has been reached.") }
      catch (_: Exception) { promise.reject("E_DEVICE_KEYSTORE", "The attendance key could not be used. Retry or register a replacement phone key.") }
    }
  }

  private fun currentAlias(scope: DeviceScope, store: KeyStore): String {
    val alias = preferences.getString(scope.aliasPrefix, null) ?: throw MissingKeyException()
    if (!alias.startsWith(scope.aliasPrefix) || !store.containsAlias(alias)) throw MissingKeyException()
    return alias
  }

  private fun publicDetails(alias: String, store: KeyStore): WritableMap {
    val publicKey = store.getCertificate(alias)?.publicKey ?: throw MissingKeyException()
    val privateKey = store.getKey(alias, null) as? PrivateKey ?: throw MissingKeyException()
    val hardware = try {
      @Suppress("DEPRECATION")
      KeyFactory.getInstance(privateKey.algorithm, "AndroidKeyStore").getKeySpec(privateKey, KeyInfo::class.java).isInsideSecureHardware
    } catch (_: Exception) { null }
    return Arguments.createMap().apply {
      putString("public_key", Base64.encodeToString(publicKey.encoded, Base64.NO_WRAP))
      putString("fingerprint", AttendanceSigning.fingerprint(publicKey.encoded))
      if (hardware == null) putNull("hardware_backed") else putBoolean("hardware_backed", hardware)
    }
  }

  private fun newKey(scope: DeviceScope, store: KeyStore): WritableMap {
    // Retain prior keys so a pending replacement never destroys the active credential.
    if (store.aliases().toList().count { it.startsWith(scope.aliasPrefix) } >= 8) throw KeyLimitException()
    val alias = scope.aliasPrefix + UUID.randomUUID().toString()
    KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
      initialize(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
        .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
        .setDigests(KeyProperties.DIGEST_SHA256)
        .setUserAuthenticationRequired(false).build())
    }.generateKeyPair()
    if (!preferences.edit().putString(scope.aliasPrefix, alias).commit()) {
      store.deleteEntry(alias)
      throw IllegalStateException("Could not retain key reference.")
    }
    return publicDetails(alias, store)
  }

  private fun getOrCreate(scope: DeviceScope): WritableMap {
    val store = keyStore()
    // Only first registration creates implicitly; a lost existing key fails closed.
    return if (preferences.contains(scope.aliasPrefix)) publicDetails(currentAlias(scope, store), store) else newKey(scope, store)
  }

  @ReactMethod fun getKey(scope: String?, promise: Promise) = run(promise) { getOrCreate(DeviceScope.parse(scope)) }
  @ReactMethod fun createKey(accountId: String?, organizationId: String?, promise: Promise) = run(promise) { getOrCreate(DeviceScope.fromIds(accountId, organizationId)) }
  @ReactMethod fun getPublicKey(accountId: String?, organizationId: String?, promise: Promise) = run(promise) {
    val scope = DeviceScope.fromIds(accountId, organizationId); val store = keyStore()
    publicDetails(currentAlias(scope, store), store)
  }
  @ReactMethod fun listPublicKeys(accountId: String?, organizationId: String?, promise: Promise) = run(promise) {
    val scope = DeviceScope.fromIds(accountId, organizationId); val store = keyStore()
    Arguments.createArray().apply {
      store.aliases().toList().filter { it.startsWith(scope.aliasPrefix) }.sorted().forEach { pushMap(publicDetails(it, store)) }
    }
  }
  @ReactMethod fun rotateKey(accountId: String?, organizationId: String?, promise: Promise) = run(promise) { newKey(DeviceScope.fromIds(accountId, organizationId), keyStore()) }

  @ReactMethod fun sign(scope: String?, message: String?, promise: Promise) = run(promise) {
    val parsed = DeviceScope.parse(scope); val bytes = AttendanceSigning.challengeBytes(parsed, message); val store = keyStore()
    signAlias(currentAlias(parsed, store), store, bytes)
  }

  @ReactMethod fun signChallenge(accountId: String?, organizationId: String?, expectedFingerprint: String?, message: String?, promise: Promise) = run(promise) {
    val scope = DeviceScope.fromIds(accountId, organizationId)
    require(expectedFingerprint != null && Regex("[0-9a-f]{64}").matches(expectedFingerprint)) { "Invalid key fingerprint." }
    val bytes = AttendanceSigning.challengeBytes(scope, message)
    val store = keyStore()
    val alias = store.aliases().toList().firstOrNull {
      it.startsWith(scope.aliasPrefix) && store.getCertificate(it)?.publicKey?.encoded?.let(AttendanceSigning::fingerprint) == expectedFingerprint
    } ?: throw MissingKeyException()
    signAlias(alias, store, bytes)
  }

  private fun signAlias(alias: String, store: KeyStore, bytes: ByteArray): String {
    val key = store.getKey(alias, null) as? PrivateKey ?: throw MissingKeyException()
    return Base64.encodeToString(AttendanceSigning.sign(key, bytes), Base64.NO_WRAP)
  }

  override fun invalidate() { executor.shutdown(); super.invalidate() }
  private class MissingKeyException : Exception()
  private class KeyLimitException : Exception()
}

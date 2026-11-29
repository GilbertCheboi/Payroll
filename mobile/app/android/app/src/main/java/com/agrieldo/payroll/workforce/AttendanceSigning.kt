package com.agrieldo.payroll.workforce

import java.nio.CharBuffer
import java.nio.charset.CodingErrorAction
import java.security.MessageDigest
import java.security.PrivateKey
import java.security.Signature
import org.json.JSONObject
import org.json.JSONTokener

internal data class DeviceScope(val accountId: String, val organizationId: String) {
  val aliasPrefix: String
    get() = "payroll-attendance-v1." + AttendanceSigning.fingerprint("$organizationId:$accountId".toByteArray(Charsets.UTF_8)) + "."

  companion object {
    private val idPattern = Regex("[1-9][0-9]{0,18}")
    fun fromIds(accountId: String?, organizationId: String?): DeviceScope {
      require(accountId != null && organizationId != null) { "Invalid account or organization scope." }
      require(listOf(accountId, organizationId).all { idPattern.matches(it) && it.toLongOrNull() != null }) { "Invalid account or organization scope." }
      return DeviceScope(accountId, organizationId)
    }
    fun parse(scope: String?): DeviceScope {
      require(scope != null) { "Invalid account or organization scope." }
      require(scope.length <= 39) { "Invalid account or organization scope." }
      val parts = scope.split(':')
      require(parts.size == 2) { "Invalid account or organization scope." }
      return fromIds(parts[1], parts[0])
    }
  }
}

internal object AttendanceSigning {
  // A bounded linear scanner rejects JSONObject's non-JSON extensions without
  // rebuilding the message. Protocol envelopes contain only strings, IDs or null.
  private fun strictFieldCount(message: String): Int {
    var index = 0
    fun whitespace() { while (index < message.length && message[index] in " \t\r\n") index++ }
    fun expect(character: Char) {
      require(index < message.length && message[index] == character) { "Invalid signing message JSON." }
      index++
    }
    fun string() {
      expect('"')
      while (index < message.length) {
        val character = message[index++]
        if (character == '"') return
        require(character >= ' ') { "Invalid signing message JSON." }
        if (character == '\\') {
          require(index < message.length) { "Invalid signing message JSON." }
          when (message[index++]) {
            '"', '\\', '/', 'b', 'f', 'n', 'r', 't' -> Unit
            'u' -> repeat(4) {
              require(index < message.length && message[index++] in "0123456789abcdefABCDEF") { "Invalid signing message JSON." }
            }
            else -> throw IllegalArgumentException("Invalid signing message JSON.")
          }
        }
      }
      throw IllegalArgumentException("Invalid signing message JSON.")
    }
    whitespace(); expect('{'); whitespace()
    var count = 0
    while (true) {
      string(); whitespace(); expect(':'); whitespace()
      require(index < message.length) { "Invalid signing message JSON." }
      when (message[index]) {
        '"' -> string()
        'n' -> { require(message.startsWith("null", index)) { "Invalid signing message JSON." }; index += 4 }
        '0' -> index++
        in '1'..'9' -> { index++; while (index < message.length && message[index] in '0'..'9') index++ }
        else -> throw IllegalArgumentException("Invalid signing message JSON.")
      }
      count++; whitespace()
      if (index < message.length && message[index] == '}') { index++; break }
      expect(','); whitespace()
    }
    whitespace()
    require(index == message.length) { "Invalid signing message JSON." }
    return count
  }
  fun fingerprint(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 0xff) }

  fun challengeBytes(scope: DeviceScope, message: String?): ByteArray {
    require(message != null && message.isNotBlank() && message.length <= 8192) { "Invalid signing message." }
    val bytes = try {
      val encoded = Charsets.UTF_8.newEncoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).encode(CharBuffer.wrap(message))
      ByteArray(encoded.remaining()).also { encoded.get(it) }
    } catch (_: Exception) { throw IllegalArgumentException("Invalid signing message encoding.") }
    require(bytes.size <= 8192) { "Signing message is too large." }
    val fieldCount = strictFieldCount(message)
    try {
      val parser = JSONTokener(message)
      val value = parser.nextValue() as? JSONObject ?: throw IllegalArgumentException("Invalid signing message.")
      require(fieldCount == value.length()) { "Duplicate challenge fields are invalid." }
      require(parser.nextClean() == '\u0000') { "Invalid signing message." }
      require(value.getString("protocol") == "payroll-device-v1") { "Unsupported signing protocol." }
      require(value.getString("purpose") in setOf("registration", "attendance")) { "Unsupported challenge purpose." }
      require(value.get("employee_id").toString() == scope.accountId && value.get("organization_id").toString() == scope.organizationId) { "Challenge scope does not match the account and organization." }
    } catch (error: IllegalArgumentException) { throw error }
      catch (_: Exception) { throw IllegalArgumentException("Invalid signing message.") }
    // Parsing validates the envelope only. Never serialize it again before signing.
    return bytes
  }

  fun sign(privateKey: PrivateKey, exactMessageBytes: ByteArray): ByteArray = Signature.getInstance("SHA256withECDSA").run {
    initSign(privateKey)
    update(exactMessageBytes)
    sign()
  }
}

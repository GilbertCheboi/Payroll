package com.agrieldo.payroll.workforce

import org.junit.Assert.*
import org.junit.Test
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec

class WorkforceContractTest {
  private val scope = DeviceScope.fromIds("42", "7")
  private fun message(employee: String = "42", org: String = "7", protocol: String = "payroll-device-v1") =
    """{"protocol":"$protocol","purpose":"attendance","employee_id":$employee,"organization_id":$org,"challenge_id":"018c7f00-1234-4567-890a-123456789abc","nonce":"test_nonce","device_id":"018c7f00-1234-4567-890a-123456789abd","payload_sha256":"${"a".repeat(64)}"}"""

  private fun invalid(block: () -> Unit) {
    try { block(); fail("Expected rejected input") } catch (_: IllegalArgumentException) { }
  }

  @Test fun scopedAliasesAreStableAndSeparate() {
    assertEquals(scope.aliasPrefix, DeviceScope.parse("7:42").aliasPrefix)
    assertNotEquals(scope.aliasPrefix, DeviceScope.fromIds("7", "42").aliasPrefix)
    assertNotEquals(scope.aliasPrefix, DeviceScope.fromIds("43", "7").aliasPrefix)
    assertNotEquals(scope.aliasPrefix, DeviceScope.fromIds("42", "8").aliasPrefix)
  }

  @Test fun malformedAndUnboundedScopesAreRejected() {
    invalid { DeviceScope.parse(null) }
    invalid { DeviceScope.fromIds(null, "7") }
    invalid { DeviceScope.fromIds("42", null) }
    listOf("", "0:42", "7:042", "7:42:1", "../7:42", "7: 42", "7:" + "9".repeat(200), "7:9223372036854775808").forEach {
      invalid { DeviceScope.parse(it) }
    }
  }

  @Test fun challengeBytesAreExactAndScoped() {
    val original = "  " + message() + "\n"
    assertArrayEquals(original.toByteArray(Charsets.UTF_8), AttendanceSigning.challengeBytes(scope, original))
    invalid { AttendanceSigning.challengeBytes(scope, message(employee="43")) }
    invalid { AttendanceSigning.challengeBytes(scope, message(org="8")) }
    invalid { AttendanceSigning.challengeBytes(scope, message(protocol="other-protocol")) }
    invalid { AttendanceSigning.challengeBytes(scope, "") }
    invalid { AttendanceSigning.challengeBytes(scope, null) }
    invalid { AttendanceSigning.challengeBytes(scope, "x".repeat(8193)) }
    invalid { AttendanceSigning.challengeBytes(scope, message() + "trailing") }
    invalid { AttendanceSigning.challengeBytes(scope, "\uD800") }
    invalid { AttendanceSigning.challengeBytes(scope, message().replace('"', "\'"[0])) }
    invalid { AttendanceSigning.challengeBytes(scope, message().dropLast(1) + ",}") }
    invalid { AttendanceSigning.challengeBytes(scope, message().dropLast(1) + ",\"purpose\":\"attendance\"}") }
  }

  @Test fun validRegistrationAndLargeBoundedEnvelopeKeepOriginalBytes() {
    val registration = message().replace("attendance", "registration").replace("\"018c7f00-1234-4567-890a-123456789abd\"", "null")
    assertArrayEquals(registration.toByteArray(Charsets.UTF_8), AttendanceSigning.challengeBytes(scope, registration))
    val large = message().replace("test_nonce", "a".repeat(7000))
    assertArrayEquals(large.toByteArray(Charsets.UTF_8), AttendanceSigning.challengeBytes(scope, large))
    invalid { AttendanceSigning.challengeBytes(scope, message().replace("test_nonce", "界".repeat(3000))) }
    invalid { AttendanceSigning.challengeBytes(scope, message().replace("test_nonce", "\\q")) }
  }

  @Test fun signaturesAreDerAndVerifyOnlyExactMessage() {
    val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
    val bytes = AttendanceSigning.challengeBytes(scope, message())
    val signature = AttendanceSigning.sign(pair.private, bytes)
    assertEquals(0x30, signature[0].toInt() and 0xff)
    val verifier = Signature.getInstance("SHA256withECDSA")
    verifier.initVerify(pair.public); verifier.update(bytes); assertTrue(verifier.verify(signature))
    verifier.initVerify(pair.public); verifier.update(bytes + byteArrayOf(32)); assertFalse(verifier.verify(signature))
    assertEquals(64, AttendanceSigning.fingerprint(pair.public.encoded).length)
  }

  @Test fun pushPayloadDropsUnknownFieldsAndRejectsInvalidRoutes() {
    val id = "018c7f00-1234-4567-890a-123456789abc"
    val payload = SafePushPayload.parse(mapOf("notification_id" to id, "category" to "payroll", "body" to "private", "salary" to "100"))!!
    assertEquals(mapOf("notification_id" to id, "category" to "payroll"), payload.data())
    assertEquals("agrieldopayroll://notifications/$id?category=payroll", payload.deepLink())
    assertNull(SafePushPayload.parse(mapOf("notification_id" to "../escape", "category" to "payroll")))
    assertNull(SafePushPayload.parse(mapOf("notification_id" to id, "category" to "https://evil")))
    assertNull(SafePushPayload.parse(emptyMap()))
  }
}

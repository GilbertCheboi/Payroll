package com.agrieldo.payroll.workforce

import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class PushScopeCoordinatorTest {
  @Test fun tokenCompletionIsRejectedAfterLogoutAndSameAccountLogin() {
    val coordinator = PushScopeCoordinator("A", {}, {})
    val request = coordinator.snapshot()!!
    coordinator.setScope(null)
    coordinator.setScope("A")

    var registeredToken: String? = null
    assertFalse(coordinator.withCurrent(request) { registeredToken = "stale-token" })
    assertNull(registeredToken)
    assertTrue(coordinator.withCurrent(coordinator.snapshot()!!) { registeredToken = "fresh-token" })
    assertEquals("fresh-token", registeredToken)
  }

  @Test fun tokenCompletionIsRejectedAfterOrganizationSwitchAndReturn() {
    val coordinator = PushScopeCoordinator("A", {}, {})
    val request = coordinator.snapshot()!!
    coordinator.setScope("B")
    coordinator.setScope("A")
    assertFalse(coordinator.withCurrent(request) { fail("Old request must not resolve") })
  }

  @Test fun repeatedActivationOfCurrentScopePreservesPendingRequest() {
    var cleanups = 0
    val coordinator = PushScopeCoordinator("A", {}, { cleanups += 1 })
    val request = coordinator.snapshot()!!
    coordinator.setScope("A")
    assertTrue(coordinator.withCurrent(request) {})
    assertEquals(0, cleanups)
  }

  @Test fun notificationPreparedBeforeLogoutCannotReappearAfterCleanup() {
    val tray = mutableListOf<String>()
    val coordinator = PushScopeCoordinator("A", {}, { tray.clear() })
    val prepared = CountDownLatch(1)
    val deliver = CountDownLatch(1)
    val executor = Executors.newSingleThreadExecutor()
    try {
      val delivery = executor.submit<Boolean> {
        val request = coordinator.snapshot()!!
        prepared.countDown()
        check(deliver.await(5, TimeUnit.SECONDS))
        coordinator.withCurrent(request) { tray.add("old-notification") }
      }
      assertTrue(prepared.await(5, TimeUnit.SECONDS))
      coordinator.setScope(null)
      coordinator.setScope("A")
      deliver.countDown()
      assertFalse(delivery.get(5, TimeUnit.SECONDS))
      assertTrue(tray.isEmpty())
    } finally {
      deliver.countDown()
      executor.shutdownNow()
    }
  }

  @Test fun logoutCleanupRunsAfterAnAlreadyStartedNotificationDelivery() {
    val tray = mutableListOf<String>()
    val operations = mutableListOf<String>()
    val coordinator = PushScopeCoordinator("A", {}, {
      operations.add("cleanup")
      tray.clear()
    })
    val deliveryStarted = CountDownLatch(1)
    val finishDelivery = CountDownLatch(1)
    val logoutStarted = CountDownLatch(1)
    val executor = Executors.newFixedThreadPool(2)
    try {
      val request = coordinator.snapshot()!!
      val delivery = executor.submit<Boolean> {
        coordinator.withCurrent(request) {
          deliveryStarted.countDown()
          check(finishDelivery.await(5, TimeUnit.SECONDS))
          operations.add("notify")
          tray.add("notification")
        }
      }
      assertTrue(deliveryStarted.await(5, TimeUnit.SECONDS))
      val logout = executor.submit {
        logoutStarted.countDown()
        coordinator.setScope(null)
      }
      assertTrue(logoutStarted.await(5, TimeUnit.SECONDS))
      finishDelivery.countDown()
      assertTrue(delivery.get(5, TimeUnit.SECONDS))
      logout.get(5, TimeUnit.SECONDS)
      assertEquals(listOf("notify", "cleanup"), operations)
      assertTrue(tray.isEmpty())
      assertNull(coordinator.snapshot())
    } finally {
      finishDelivery.countDown()
      executor.shutdownNow()
    }
  }
}

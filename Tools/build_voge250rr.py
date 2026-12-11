from pathlib import Path

root = Path('build/android/app/src/main/java/com/example/carwithin')


def replace_required(path, old, new):
    text = path.read_text()
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f'{path}: expected one match, got {count}: {old[:100]!r}')
    path.write_text(text.replace(old, new))


session = root / 'PxcSession.kt'
replace_required(session, '    private val frameRequested = AtomicBoolean(false)\n    private val frameLock = Object()\n', '    private val frameRequests = PxcFrameRequestQueue()\n    private val emptyReplies = AtomicInteger(0)\n')
replace_required(session, '                    freshIdrResetRequested.set(true)\n', '                    frameRequests.reset()\n                    freshIdrResetRequested.set(true)\n')
replace_required(session, '''                PxcProtocol.AUX_DATA_NEXT -> {
                    synchronized(frameLock) {
                        frameRequested.set(true)
                        frameLock.notifyAll()
                    }
                }
''', '                PxcProtocol.AUX_DATA_NEXT -> frameRequests.onRequest()\n')
text = session.read_text()
start = text.index('    /** Non-consuming peek: true while an aux 114 frame request waits to be served. */')
end = text.index('    fun isMediaReady(): Boolean', start)
replacement = '''    /** Non-consuming peek: true while at least one aux 114 request waits. */
    fun hasFrameRequest(): Boolean = frameRequests.hasPending()

    fun consumeFrameRequest(timeoutMs: Long): Boolean = frameRequests.consume(timeoutMs)

    /** A pull without a fresh access unit receives a zero-length H.264 response. */
    fun sendEmpty() {
        val socket = videoSocket.get() ?: throw IOException("PXC video socket not connected")
        synchronized(socket) {
            val out = socket.getOutputStream()
            out.write(ByteArray(4))
            out.flush()
        }
        val n = emptyReplies.incrementAndGet()
        if (n <= 5 || n % 60 == 0) logger.log("INFO", "PXC_VIDEO_TX", "emptyReply#$n bytes=0")
    }

    fun sendAnnexB(accessUnit: ByteArray) {
        val socket = videoSocket.get() ?: throw IOException("PXC video socket not connected")
        if (accessUnit.size < 5) throw IOException("Annex B access unit too small")
        if (!(accessUnit[0] == 0.toByte() && accessUnit[1] == 0.toByte() && accessUnit[2] == 0.toByte() && accessUnit[3] == 1.toByte())) {
            throw IOException("PXC expects Annex B start code")
        }
        val bb = ByteBuffer.allocate(4 + accessUnit.size).order(ByteOrder.LITTLE_ENDIAN)
        bb.putInt(accessUnit.size)
        bb.put(accessUnit)
        val bytes = bb.array()
        synchronized(socket) {
            val out = socket.getOutputStream()
            out.write(bytes)
            out.flush()
        }
        val n = framesSent.incrementAndGet()
        lastFrameAt.set(System.currentTimeMillis())
        if (n <= 5 || n % 60 == 0) {
            logger.log("INFO", "PXC_VIDEO_TX", "frame#$n bytes=${accessUnit.size}")
        }
    }

'''
session.write_text(text[:start] + replacement + text[end:])
replace_required(session, '        ready.countDown()\n        synchronized(frameLock) { frameLock.notifyAll() }\n', '        ready.countDown()\n        frameRequests.close()\n')
replace_required(session, '.put("package", context.packageName)', '.put("package", "net.easyconn.carman.neutral")')
replace_required(session, 'JSONObject().put("phoneType", "Android").put("packageName", context.packageName)', 'JSONObject().put("phoneType", "Android").put("packageName", "net.easyconn.carman.neutral")')

protocol = root / 'PxcProtocol.kt'
replace_required(protocol, '        val encoder = if (encoderRaw == 0) 2 else encoderRaw\n', '        // The 250RR firmware requires encoder=2 even when its request omits it.\n        val encoder = 2\n')
replace_required(protocol, '        val height = if (rawH % 2 == 0) rawH else rawH + 1\n', '        val height = rawH and 1.inv()\n')

profile = root / 'StreamProfile.java'
replace_required(profile, '    public static StreamProfile voge250rr(){return new StreamProfile(1280,720,30,4500000,0,Scale.CROP,Codec.H264,80,Transport.PXC);}\n', '    public static StreamProfile voge250rr(){return new StreamProfile(800,480,30,4500000,0,Scale.FIT,Codec.H264,80,Transport.PXC);}\n')

mirror = root / 'MirrorSession.java'
replace_required(mirror, '            byte[] pxcLatestFrame=null;\n            byte[] pxcLastSent=null;\n', '            byte[] pxcLatestFrame=null;\n')
replace_required(mirror, '                    pxcLatestFrame=null; pxcLastSent=null;\n', '                    pxcLatestFrame=null;\n')
replace_required(mirror, '                if(thinker!=null) thinker.checkHealth();\n', '                if(thinker!=null) thinker.checkHealth();\n                if(pxc!=null) pxc.checkHealth();\n')
replace_required(mirror, '''                // 仪表每个 114 拉帧请求都立即应答：有新的就发新的，没有就重复上一帧。
                if(pxc!=null && !waitingFreshIdr && (pxcLatestFrame!=null||pxcLastSent!=null) && pxc.awaitFrameRequest(0)) {
                    byte[] toSend=pxcLatestFrame!=null?pxcLatestFrame:pxcLastSent;
                    boolean repeated=toSend==pxcLastSent;
                    pxc.sendAvc(toSend);
                    pxcLastSent=toSend;
                    pxcLatestFrame=null;
                    packets[0]++; bytes[0]+=toSend.length;
                    if(pxcPump!=null) {
                        String pumpLine=pxcPump.onServe(toSend.length,repeated,SystemClock.elapsedRealtime());
                        if(pumpLine!=null) listener.log(pumpLine);
                    }
                }
''', '''                // 每次 114 都回应；无新帧写零长度，绝不重发旧 P 帧。
                if(pxc!=null && pxc.awaitFrameRequest(0)) {
                    byte[] toSend=waitingFreshIdr?null:pxcLatestFrame;
                    int responseBytes=toSend==null?0:toSend.length;
                    if(toSend==null) pxc.sendEmpty(); else pxc.sendAvc(toSend);
                    pxcLatestFrame=null;
                    packets[0]++; bytes[0]+=responseBytes;
                    if(pxcPump!=null) {
                        String pumpLine=pxcPump.onServe(responseBytes,false,SystemClock.elapsedRealtime());
                        if(pumpLine!=null) listener.log(pumpLine);
                    }
                }
''')

(root / 'PxcFrameRequestQueue.kt').write_text('''package com.example.carwithin

import java.io.IOException

/** Counts every dashboard pull; a boolean would merge bursts and desynchronise TCP replies. */
internal class PxcFrameRequestQueue(private val limit: Int = 64) {
    private val monitor = Object()
    @Volatile private var pending = 0
    @Volatile private var running = true

    fun hasPending(): Boolean = pending > 0
    fun pendingCount(): Int = pending

    fun onRequest() {
        synchronized(monitor) {
            if (!running) return
            if (pending >= limit) throw IOException("PXC 拉帧积压达到 $limit，结束旧会话以等待关键帧恢复")
            pending++
            monitor.notifyAll()
        }
    }

    fun consume(timeoutMs: Long): Boolean {
        val deadline = System.currentTimeMillis() + timeoutMs.coerceAtLeast(0)
        synchronized(monitor) {
            while (running) {
                if (pending > 0) {
                    pending--
                    return true
                }
                val waitMs = deadline - System.currentTimeMillis()
                if (waitMs <= 0) return false
                try {
                    monitor.wait(waitMs)
                } catch (_: InterruptedException) {
                    Thread.currentThread().interrupt()
                    return false
                }
            }
            return false
        }
    }

    fun reset() {
        synchronized(monitor) { pending = 0 }
    }

    fun close() {
        running = false
        synchronized(monitor) {
            pending = 0
            monitor.notifyAll()
        }
    }
}
''')

test = Path('build/android/app/src/test/java/com/example/carwithin/Voge250rrHardeningTest.kt')
test.write_text('''package com.example.carwithin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder

class Voge250rrHardeningTest {
    @Test
    fun everyPullIsCountedAndBacklogIsBounded() {
        val queue = PxcFrameRequestQueue()
        repeat(64) { queue.onRequest() }
        assertEquals(64, queue.pendingCount())
        try {
            queue.onRequest()
            throw AssertionError("65th unserved pull must fail")
        } catch (_: IOException) {}
        repeat(64) { assertTrue(queue.consume(0)) }
        assertFalse(queue.consume(0))
        assertEquals(0, queue.pendingCount())
    }

    @Test
    fun mediaRestartDropsOldPullsAndCloseWakesConsumers() {
        val queue = PxcFrameRequestQueue()
        repeat(7) { queue.onRequest() }
        queue.reset()
        assertFalse(queue.consume(0))
        queue.onRequest()
        queue.close()
        assertFalse(queue.consume(1000))
        assertEquals(0, queue.pendingCount())
    }

    @Test
    fun captureReplyUsesEncoderTwoAndFloorsBothDimensions() {
        val body = ByteBuffer.allocate(32).order(ByteOrder.LITTLE_ENDIAN)
            .putShort(801).putShort(481).putInt(30).putInt(5).array()
        val config = PxcProtocol.parseCaptureConfig(body)
        assertEquals(800, config.width)
        assertEquals(480, config.height)
        assertEquals(2, config.encoder)
        val ack = PxcProtocol.buildCaptureAck(config)
        assertEquals(9, ack.size)
        val decoded = ByteBuffer.wrap(ack).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals(2, decoded.int)
        assertEquals(800, decoded.short.toInt())
        assertEquals(480, decoded.short.toInt())
    }
}
''')

print('VOGE 250RR hardening applied successfully')

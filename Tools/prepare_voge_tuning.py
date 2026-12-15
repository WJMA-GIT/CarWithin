from pathlib import Path
import runpy

p = Path('ci/Tools/build_voge250rr_smooth.py')
s = p.read_text()
old = "patch(mirror, '                    pxcLatestFrame=null;\\n', '                    pxcFrames.clear(); pxcLastSent=null;\\n')"
new = "patch(mirror, '                    pxcLatestFrame=null;\\n                    waitingFreshIdr=true;', '                    pxcFrames.clear(); pxcLastSent=null;\\n                    waitingFreshIdr=true;')"
assert s.count(old) == 1
s = s.replace(old, new)
s = '\n'.join(line for line in s.split('\n') if '==1 else None' not in line)
s = s.replace("patch(service,'    private fun record(message: String) {','    private fun record(message: String) {", "patch(service,'    internal fun record(message: String) {','    internal fun record(message: String) {\n        PxcTuneLog.add(this, message)')
s = s.replace('private var pxcGeneration = 0L\n    private var ninebotRecoveryAttempts', 'private var pxcGeneration = 0L\n    private var pxcRecoveryAttempts = 0\n    private var ninebotRecoveryAttempts')
s = s.replace('1000L shl ninebotRecoveryAttempts.coerceAtMost(5)', '1000L shl pxcRecoveryAttempts.coerceAtMost(5)')
s = s.replace('ninebotRecoveryAttempts = (ninebotRecoveryAttempts + 1).coerceAtMost(5)', 'pxcRecoveryAttempts = (pxcRecoveryAttempts + 1).coerceAtMost(5)')
s = s.replace('"com.xmz28.carwithin.voge250rr.smooth"', '"com.xmz28.carwithin.voge250rr.tuning"')
# The existing PXC canvas policy and test enforce a strict 5 Mbps encoder
# contract cap. Do not raise PxcSettings.MAX_BITRATE to 8 Mbps; its 8 Mbps
# preset will safely clamp to this cap until vehicle firmware support is proven.
s = '\n'.join(line for line in s.split('\n') if 'MAX_BITRATE = 5_000_000' not in line or 'patch(settings' not in line)
checked = p.with_name('build_voge250rr_smooth_checked.py')
checked.write_text(s)
runpy.run_path(str(checked), run_name='__main__')
root = Path('build/android/app/src/main/java/com/example/carwithin')
assert 'pxcLatestFrame' not in (root / 'MirrorSession.java').read_text()
assert 'PxcTuneLog.add(this, message)' in (root / 'ProjectionService.kt').read_text()
settings = (root / 'PxcSettings.kt').read_text()
assert 'const val MAX_BITRATE = 5_000_000' in settings

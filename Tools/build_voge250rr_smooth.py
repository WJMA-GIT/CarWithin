from pathlib import Path

mirror = Path('build/android/app/src/main/java/com/example/carwithin/MirrorSession.java')
text = mirror.read_text()
old_decl = '            byte[] pxcLatestFrame=null;\n'
if text.count(old_decl) != 1:
    raise RuntimeError(f'expected one latest-frame declaration, got {text.count(old_decl)}')
text = text.replace(old_decl, old_decl + '            byte[] pxcLastSent=null;\n')
old_reset = '                    pxcLatestFrame=null;\n                    waitingFreshIdr=true; freshIdrSince=now; freshIdrDropped=0;\n'
if text.count(old_reset) != 1:
    raise RuntimeError(f'expected one IDR reset block, got {text.count(old_reset)}')
text = text.replace(old_reset, '                    pxcLatestFrame=null; pxcLastSent=null;\n                    waitingFreshIdr=true; freshIdrSince=now; freshIdrDropped=0;\n')
old = '''                // 每次 114 都回应；无新帧写零长度，绝不重发旧 P 帧.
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
'''
new = '''                // 每个 114 都立即应答。正常播放期间无新帧时复用上一访问单元，
                // 与已实车验证的 PXC 行为一致，避免零长度包被老仪表判为流中断。
                if(pxc!=null && pxc.awaitFrameRequest(0)) {
                    byte[] toSend=waitingFreshIdr?null:(pxcLatestFrame!=null?pxcLatestFrame:pxcLastSent);
                    int responseBytes=toSend==null?0:toSend.length;
                    if(toSend==null) pxc.sendEmpty(); else pxc.sendAvc(toSend);
                    if(toSend!=null) pxcLastSent=toSend;
                    pxcLatestFrame=null;
                    packets[0]++; bytes[0]+=responseBytes;
                    if(pxcPump!=null) {
                        String pumpLine=pxcPump.onServe(responseBytes,toSend!=null && toSend==pxcLastSent && pxcLatestFrame==null,SystemClock.elapsedRealtime());
                        if(pumpLine!=null) listener.log(pumpLine);
                    }
                }
'''
# The generated builder script has only the ASCII-compatible comment text below.
if text.count(old) != 1:
    old = '''                // 每次 114 都回应；无新帧写零长度，绝不重发旧 P 帧。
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
'''
if text.count(old) != 1:
    raise RuntimeError(f'expected one frame response block, got {text.count(old)}')
new = '''                // Every dashboard pull is answered. When the source has no fresh access unit,
                // repeat the last one during normal playback; old firmware treats empty video
                // packets as a stalled stream. After 112, wait for a fresh IDR as before.
                if(pxc!=null && pxc.awaitFrameRequest(0)) {
                    boolean hadFresh=pxcLatestFrame!=null;
                    byte[] toSend=waitingFreshIdr?null:(hadFresh?pxcLatestFrame:pxcLastSent);
                    int responseBytes=toSend==null?0:toSend.length;
                    if(toSend==null) pxc.sendEmpty(); else pxc.sendAvc(toSend);
                    if(toSend!=null) pxcLastSent=toSend;
                    pxcLatestFrame=null;
                    packets[0]++; bytes[0]+=responseBytes;
                    if(pxcPump!=null) {
                        String pumpLine=pxcPump.onServe(responseBytes,!hadFresh && toSend!=null,SystemClock.elapsedRealtime());
                        if(pumpLine!=null) listener.log(pumpLine);
                    }
                }
'''
text = text.replace(old, new)
mirror.write_text(text)
print('PXC pull loop patched: repeat last access unit until a fresh one is available')
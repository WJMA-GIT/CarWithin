from pathlib import Path

root = Path('build/android/app/src/main/java/com/example/carwithin')
def patch(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1, (str(path), text.count(old), old[:100])
    path.write_text(text.replace(old,new))

# A small FIFO preserves H.264 reference order. Never discard a P frame and then
# transmit a dependent P frame, nor confuse repeated replies with unique FPS.
mirror = root/'MirrorSession.java'
patch(mirror, '            byte[] pxcLatestFrame=null;\n', '            ArrayDeque<byte[]> pxcFrames=new ArrayDeque<>();\n            byte[] pxcLastSent=null;\n            long pxcUnique=0,pxcRepeated=0,pxcBytes=0,pxcWindowAt=SystemClock.elapsedRealtime();\n')
patch(mirror, '                    pxcLatestFrame=null;\n', '                    pxcFrames.clear(); pxcLastSent=null;\n')
patch(mirror, 'bitrate = PxcCanvasPolicy.bitrateFor(width, height, profile.bitrate());', 'bitrate = PxcSettings.bitrate(context);')
patch(mirror, 'final int fps = negotiatedFps > 0 ? negotiatedFps : profile.fps();', 'final int fps = pxc!=null ? PxcTuning.encoderFps(context,negotiatedFps) : (negotiatedFps > 0 ? negotiatedFps : profile.fps());')
patch(mirror, 'nextFrame=FramePacing.nextDeadline(now,nextFrame,profile.fps());', 'nextFrame=FramePacing.nextDeadline(now,nextFrame,fps);')
patch(mirror, 'boolean pxcDemand = pxc!=null && (waitingFreshIdr || pxc.hasPendingFrameRequest());', 'boolean pxcDemand = pxc!=null && pxcFrames.size()+inFlight.size()<3;')
patch(mirror, '                            pxcLatestFrame=data;', '                            pxcFrames.addLast(data);') if mirror.read_text().count('                            pxcLatestFrame=data;')==1 else None
# Both fresh-IDR and normal branches must enqueue, without overwriting references.
t = mirror.read_text()
assert t.count('pxcLatestFrame=data;') == 2
t = t.replace('pxcLatestFrame=data;', 'pxcFrames.addLast(data);')
mirror.write_text(t)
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
new = '''                // Compatibility behavior from PR143: hold pulls until the first fresh IDR;
                // afterwards repeat only when no new unit exists. Repeats are NOT unique FPS.
                if(pxc!=null && !waitingFreshIdr && (!pxcFrames.isEmpty()||pxcLastSent!=null) && pxc.awaitFrameRequest(0)) {
                    boolean repeated=pxcFrames.isEmpty();
                    byte[] toSend=repeated?pxcLastSent:pxcFrames.removeFirst();
                    long txAt=SystemClock.elapsedRealtimeNanos();
                    pxc.sendAvc(toSend);
                    long txNs=SystemClock.elapsedRealtimeNanos()-txAt;
                    sendNs+=txNs; sendMaxNs=Math.max(sendMaxNs,txNs); sendCount++;
                    pxcLastSent=toSend;
                    if(repeated)pxcRepeated++;else pxcUnique++;
                    pxcBytes+=toSend.length;
                    packets[0]++;bytes[0]+=toSend.length;
                    if(pxcPump!=null) {
                        String line=pxcPump.onServe(toSend.length,repeated,SystemClock.elapsedRealtime());
                        if(line!=null)listener.log(line);
                    }
                }
'''
patch(mirror,old,new)
patch(mirror, '                    listener.stats((self?', '''                    if(pxc!=null) {
                        long window=Math.max(1,now-pxcWindowAt);
                        String meter=String.format(Locale.US,"有效发送 %.1f FPS · 重复应答 %.1f/s · 实际 %.2f Mbps · 队列 %d",pxcUnique*1000.0/window,pxcRepeated*1000.0/window,pxcBytes*0.008/window,pxcFrames.size());
                        listener.log(meter);
                        listener.stats(rates+"\\n"+meter+"\\n目标 "+fps+" FPS / "+bitrate/1000000.0+" Mbps（非屏幕实测）");
                        pxcUnique=0;pxcRepeated=0;pxcBytes=0;pxcWindowAt=now;
                    } else listener.stats((self?''')
# Keep explicit FPS logs consistent with negotiated pacing.
patch(mirror, 'listener.log("FPS："+rates+"，目标 "+profile.fps()+" FPS");', 'listener.log("FPS："+rates+"，目标 "+fps+" FPS");')

settings=root/'PxcSettings.kt'
patch(settings,'const val MAX_BITRATE = 5_000_000','const val MAX_BITRATE = 8_000_000')
patch(settings,'    fun bitrate(context: Context): Int =','    @JvmStatic\n    fun bitrate(context: Context): Int =')
(root/'PxcTuning.java').write_text('''package com.example.carwithin;
import android.content.Context;
public final class PxcTuning {
    public static int encoderFps(Context context,int negotiated) {
        int cap=context.getSharedPreferences("voge_pxc",0).getInt("target_fps",30);
        return clampFps(cap,negotiated);
    }
    public static int clampFps(int requested,int negotiated) {
        int cap=Math.max(20,Math.min(60,requested));
        return Math.min(cap,negotiated>0?Math.max(1,Math.min(60,negotiated)):30);
    }
}
''')
# Automatic PXC recovery is invalidated on explicit stop, pause, model change or
# source replacement. No phantom reconnect after user stops.
service=root/'ProjectionService.kt'
patch(service,'    private var ninebotRecoveryAttempts = 0','    private var pxcGeneration = 0L\n    private var ninebotRecoveryAttempts = 0')
patch(service,'    private fun stopOutput(message: String = "投屏已停止") {','    private fun stopOutput(message: String = "投屏已停止") {\n        pxcGeneration++')
old='''                    main.post { if (output === session) stopOutput(reason ?: "仪表投屏会话已结束") }'''
new='''                    main.post {
                        if (output === session) {
                            val activeSource = source
                            stopOutput(reason ?: "仪表连接中断，等待自动恢复")
                            val token = pxcGeneration
                            val delayMs = (1000L shl ninebotRecoveryAttempts.coerceAtMost(5)).coerceAtMost(30000L)
                            ninebotRecoveryAttempts = (ninebotRecoveryAttempts + 1).coerceAtMost(5)
                            if (!testPattern && activeSource != null) {
                                record("PXC 自动恢复：${delayMs / 1000} 秒后重试；暂停投屏可取消")
                                main.postDelayed({
                                    if (pxcGeneration == token && source === activeSource && state.value.model == pxcModel && output == null) startOutput(false)
                                }, delayMs)
                            }
                        }
                    }'''
patch(service,old,new)
# Preserve normal UI, add a separate tuning launcher. Start with this model only
# on a fresh install, never overwrite the user's saved selection.
patch(service,'val initialModel = savedModel ?: state.value.model','val initialModel = savedModel ?: InstrumentModel.VOGE_250RR')
# Make existing statistics accessible from the tuning launcher's log viewer.
patch(service,'    private fun record(message: String) {','    private fun record(message: String) {\n        PxcTuneLog.add(this, message)')
(root/'PxcTuneLog.java').write_text('''package com.example.carwithin;
import android.content.Context;
import java.io.*;
public final class PxcTuneLog {
    public static synchronized void add(Context c,String line) {
        // Deliberately record aggregate diagnostics only: no HUID, identity, IP,
        // credentials or raw control payloads.
        if(!(line.startsWith("FPS：")||line.startsWith("有效发送 ")||line.startsWith("手机耗时：")||line.startsWith("PXC 自动恢复：")))return;
        try {
            File f=new File(c.getFilesDir(),"pxc-performance.log");
            if(f.length()>131072)new FileOutputStream(f,false).close();
            try(FileWriter w=new FileWriter(f,true)){w.write(System.currentTimeMillis()+" "+line+"\\n");}
        } catch(IOException ignored){}
    }
}
''')
manifest=Path('build/android/app/src/main/AndroidManifest.xml')
patch(manifest,'        <activity\n            android:name=".MainActivity"','''        <uses-library android:name="org.apache.http.legacy" android:required="false" />
        <activity android:name=".PxcTuningActivity" android:exported="true" android:label="250RR 调优" android:theme="@android:style/Theme.Material.Light.NoActionBar">
            <intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>
        </activity>
        <activity
            android:name=".MainActivity"''')
# Only one launcher per installed package.
text=manifest.read_text()
start=text.index('            <intent-filter>',text.index('android:name=".MainActivity"'))
end=text.index('            </intent-filter>',start)+len('            </intent-filter>')
manifest.write_text(text[:start]+text[end:])
(root/'PxcTuningActivity.java').write_text('''package com.example.carwithin;
import android.app.*;
import android.os.*;
import android.content.*;
import android.widget.*;
import java.io.*;
public final class PxcTuningActivity extends Activity {
    TextView status;
    public void onCreate(Bundle b) {
        super.onCreate(b);
        ScrollView sc=new ScrollView(this);LinearLayout box=new LinearLayout(this);box.setOrientation(1);box.setPadding(28,48,28,24);sc.addView(box);setContentView(sc);
        TextView title=new TextView(this);title.setText("250RR · CarLife 调优版");title.setTextSize(25);box.addView(title);
        TextView info=new TextView(this);info.setText("只转发 CarLife / Car+ 页面，不投手机全屏。\\n\\n有效帧率受源视频、仪表协商和硬件限制。60 次拉帧不等于 60 个不同画面。高码率不等于高帧率。\\n选择档位后请先在主界面停止 CarLife，再重新启动。推荐先用兼容档；高码率档可能增加延迟或断连。\\n");box.addView(info);
        status=new TextView(this);box.addView(status);refresh();
        button(box,"兼容档 · 目标30帧 / 5 Mbps",()->preset(30,5000000));
        button(box,"高画质 · 目标30帧 / 8 Mbps（实验）",()->preset(30,8000000));
        button(box,"高帧率 · 最高60帧 / 8 Mbps（实验）",()->preset(60,8000000));
        button(box,"打开 CarLife 与仪表连接",()->startActivity(new Intent(this,MainActivity.class)));
        button(box,"查看性能记录",()->{
            StringBuilder out=new StringBuilder();
            try(BufferedReader r=new BufferedReader(new FileReader(new File(getFilesDir(),"pxc-performance.log")))){String l;while((l=r.readLine())!=null)out.append(l).append('\\n');}catch(IOException e){out.append("暂无记录。连接仪表并运动画面后，查看来源、编码、有效发送帧率。重复应答不算有效帧。");}
            if(out.length()>16000)out.delete(0,out.length()-16000);
            TextView v=new TextView(this);v.setText(out);v.setTextIsSelectable(true);v.setPadding(16,16,16,16);ScrollView s=new ScrollView(this);s.addView(v);new AlertDialog.Builder(this).setTitle("本机统计 · 非仪表实测帧率").setView(s).setPositiveButton("关闭",null).show();
        });
    }
    void refresh(){android.content.SharedPreferences p=getSharedPreferences("voge_pxc",0);status.setText("当前：最高 "+p.getInt("target_fps",30)+" FPS / "+p.getInt("pxc_bitrate",5000000)/1000000.0+" Mbps\\n仪表若只协商30帧，60档仍限制到30帧。\\n");}
    void preset(int fps,int bitrate){getSharedPreferences("voge_pxc",0).edit().putInt("target_fps",fps).putInt("pxc_bitrate",bitrate).apply();refresh();Toast.makeText(this,"已保存；停止并重新启动 CarLife 后生效",Toast.LENGTH_LONG).show();}
    void button(LinearLayout box,String name,Runnable action){Button b=new Button(this);b.setText(name);b.setOnClickListener(v->action.run());box.addView(b);}
}
''')
(root.parent.parent.parent.parent/'test').exists() # no side effects
p=Path('build/android/app/src/test/java/com/example/carwithin/PxcTuningTest.java')
p.write_text('''package com.example.carwithin;
import org.junit.Test;
import static org.junit.Assert.*;
public class PxcTuningTest {
 @Test public void respectsNegotiatedRate(){assertEquals(30,PxcTuning.clampFps(60,30));assertEquals(25,PxcTuning.clampFps(30,25));assertEquals(60,PxcTuning.clampFps(60,60));}
 @Test public void fallbackIsNotSixty(){assertEquals(30,PxcTuning.clampFps(60,0));assertEquals(60,PxcTuning.clampFps(240,240));}
}
''')
# Fresh installs default to the compatibility preset.
patch(settings,'const val DEFAULT_BITRATE = 4_500_000','const val DEFAULT_BITRATE = 5_000_000')
print('Applied bounded FIFO, consistent negotiated pacing, tuning UI and cancellable recovery')

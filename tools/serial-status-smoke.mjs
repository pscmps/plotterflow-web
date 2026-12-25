const base = process.env.PLOTTERFLOW_CDP_BASE || "http://127.0.0.1:9333";
const appUrl = process.argv[2] || "http://127.0.0.1:8765/";
const target = await (await fetch(`${base}/json/new?about:blank`, { method: "PUT" })).json();
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => { socket.addEventListener("open", resolve, { once: true }); socket.addEventListener("error", reject, { once: true }); });
let sequence=0;const pending=new Map(),exceptions=[];
socket.addEventListener("message",event=>{const message=JSON.parse(event.data);if(message.id&&pending.has(message.id)){const callbacks=pending.get(message.id);pending.delete(message.id);message.error?callbacks.reject(new Error(message.error.message)):callbacks.resolve(message.result);}if(message.method==="Runtime.exceptionThrown")exceptions.push(message.params.exceptionDetails.text);});
function send(method,params={}){const id=++sequence;return new Promise((resolve,reject)=>{pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});}
const delay=milliseconds=>new Promise(resolve=>setTimeout(resolve,milliseconds));
async function evaluate(expression){for(let attempt=0;attempt<40;attempt++){try{const response=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});if(response.exceptionDetails)throw new Error(response.exceptionDetails.exception?.description||response.exceptionDetails.text);return response.result.value;}catch(error){if(!/execution context|Cannot find context/i.test(error.message)||attempt===39)throw error;await delay(50);}}}
await send("Runtime.enable");await send("Page.enable");
await send("Page.navigate",{url:appUrl});
let appReady=false;
for(let attempt=0;attempt<100;attempt++){if(await evaluate(`document.documentElement?.dataset.plotterflowReady==='true'`)){appReady=true;break;}await delay(100);}
if(!appReady){const pageState=await evaluate(`({url:location.href,readyState:document.readyState,title:document.title,scripts:[...document.scripts].map(script=>script.src)})`);throw new Error(`PlotterFlow did not become ready: ${JSON.stringify(pageState)}`);}
await evaluate(`(() => { const toggle=document.querySelector('#developmentModeToggle'); if(!toggle.checked){toggle.checked=true;toggle.dispatchEvent(new Event('change',{bubbles:true}));} return true; })()`);
await evaluate(`handleSerialLine('<Idle|MPos:12.500,-3.000,0.000|WCO:2.500,-1.000,0.000>')`);
const derived=await evaluate(`({x:document.querySelector('#serialXPosition').textContent,y:document.querySelector('#serialYPosition').textContent,status:document.querySelector('#machineState').textContent,source:document.querySelector('#positionSource').textContent})`);
await evaluate(`handleSerialLine('<Jog|WPos:4.250,5.500,0.000>')`);
const direct=await evaluate(`({x:document.querySelector('#serialXPosition').textContent,y:document.querySelector('#serialYPosition').textContent,status:document.querySelector('#machineState').textContent})`);
await evaluate(`(() => { window.__serialWrites=[];window.state.writer={write:async bytes=>window.__serialWrites.push(new TextDecoder().decode(bytes))};document.querySelector('#setXyZero').click();setTimeout(()=>handleSerialLine('ok'),20);return true;})()`);
await delay(100);
const zero=await evaluate(`({writes:window.__serialWrites,x:document.querySelector('#serialXPosition').textContent,y:document.querySelector('#serialYPosition').textContent})`);
const pfdbg=await evaluate(`(() => {
  const log=document.querySelector('#serialLog');
  log.innerHTML='';window.state.sending=true;window.state.settings.controllerProfile='pico2-tmc2209-planar';
  handleSerialLine('[MSG:PFDBG END axis=X result=ok]');
  handleSerialLine('[MSG:ordinary message]');
  const planar=[...log.children].map(item=>item.textContent);
  log.innerHTML='';window.state.settings.controllerProfile='grbl-fluidnc';
  handleSerialLine('[MSG:PFDBG END axis=X result=ok]');
  const grbl=[...log.children].map(item=>item.textContent);
  window.state.sending=false;
  return {planar,grbl};
})()`);
const planarProfile=await evaluate(`({footer:window.CONTROLLER_PROFILES['pico2-tmc2209-planar'].settings.footer,initializeCommand:window.CONTROLLER_PROFILES['pico2-tmc2209-planar'].settings.initializeCommand,jogAutoDisable:window.CONTROLLER_PROFILES['pico2-tmc2209-planar'].settings.jogAutoDisable,grblFooter:window.CONTROLLER_PROFILES['grbl-fluidnc'].settings.footer,grblJogAutoDisable:window.CONTROLLER_PROFILES['grbl-fluidnc'].settings.jogAutoDisable})`);
const planarJog=await evaluate(`(() => { applyControllerProfile('pico2-tmc2209-planar'); return {stateStep:window.state.settings.jogStep,stateFeed:window.state.settings.jogFeed,uiStep:document.querySelector('#jogStep').value,uiFeed:document.querySelector('#jogFeed').value,preview:document.querySelector('#jogCommandPreview').textContent}; })()`);
const drvDebug=await evaluate(`(() => {
  const log=document.querySelector('#serialLog');
  log.innerHTML='';window.state.sending=true;window.state.settings.controllerProfile='pico2-drv8835-planar';
  handleSerialLine('[MSG:DRV8835 armed=1 outputs=HiZ]');
  handleSerialLine('[MSG:ordinary message]');
  const lines=[...log.children].map(item=>item.textContent);
  window.state.sending=false;
  return lines;
})()`);
const drvProfile=await evaluate(`(() => { applyControllerProfile('pico2-drv8835-planar'); const profile=window.CONTROLLER_PROFILES['pico2-drv8835-planar']; return {header:profile.settings.header,footer:profile.settings.footer,initializeCommand:profile.settings.initializeCommand,jogAutoDisable:profile.settings.jogAutoDisable,stateStep:window.state.settings.jogStep,stateFeed:window.state.settings.jogFeed,uiStep:document.querySelector('#jogStep').value,uiFeed:document.querySelector('#jogFeed').value}; })()`);
const armTelemetry=await evaluate(`new Promise(resolve => {
  applyControllerProfile('pico2-drv8835-planar');
  window.state.armCalibration={offset1:0,offset2:0,invert1:false,invert2:false,calibrated:false};
  localStorage.removeItem('plotterflow.armCalibration');
  renderPlanarArm();
  const initial={hidden:document.querySelector('#planarArmPanel').hidden,enabled:window.state.positionTelemetryEnabled};
  window.__armWrites=[];
  window.state.writer={write:async bytes=>window.__armWrites.push(new TextDecoder().decode(bytes))};
  const toggle=document.querySelector('#positionTelemetryToggle');
  toggle.checked=true;
  toggle.dispatchEvent(new Event('change',{bubbles:true}));
  setTimeout(()=>handleSerialLine('ok'),20);
  setTimeout(()=>{
    handleSerialLine('<Idle|WPos:1.000,2.000,0.000|AS5600:3,3,1024,2048,90.000,180.000>');
    setTimeout(()=>{
      const live={enabled:window.state.positionTelemetryEnabled,toggle:toggle.checked,j1:document.querySelector('#armJ1Angle').textContent,j2:document.querySelector('#armJ2Angle').textContent,j1Status:document.querySelector('#armJ1Status').textContent,j2Status:document.querySelector('#armJ2Status').textContent};
      document.querySelector('#calibrateArmDown').click();
      const calibrated={j1:document.querySelector('#armJ1Angle').textContent,j2:document.querySelector('#armJ2Angle').textContent,saved:window.state.armCalibration.calibrated};
      toggle.checked=false;
      toggle.dispatchEvent(new Event('change',{bubbles:true}));
      setTimeout(()=>handleSerialLine('ok'),20);
      setTimeout(()=>{
        const stopped={enabled:window.state.positionTelemetryEnabled,toggle:toggle.checked};
        window.state.writer=null;
        applyControllerProfile('grbl-fluidnc');
        resolve({initial,live,calibrated,stopped,writes:window.__armWrites,hiddenAfterProfileChange:document.querySelector('#planarArmPanel').hidden,capability:window.CONTROLLER_PROFILES['pico2-drv8835-planar'].capabilities?.positionSensors});
      },70);
    },180);
  },80);
})`);
const keyboardJog=await evaluate(`new Promise(resolve => {
  switchTab('serial');
  window.__serialWrites=[];
  window.state.writer={write:async bytes=>window.__serialWrites.push(new TextDecoder().decode(bytes))};
  const toggle=document.querySelector('#keyboardJogToggle');
  toggle.checked=true;
  toggle.dispatchEvent(new Event('change',{bubbles:true}));
  const leftEvent=new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true,cancelable:true});
  const handled=!document.dispatchEvent(leftEvent);
  setTimeout(()=>handleSerialLine('ok'),20);
  setTimeout(()=>{
    const afterJog=window.__serialWrites.length;
    const enabled={checked:toggle.checked,label:document.querySelector('#keyboardJogState').textContent,state:window.state.keyboardJogEnabled};
    const feed=document.querySelector('#jogFeed');
    feed.focus();
    feed.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true,cancelable:true}));
    feed.blur();
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',repeat:true,bubbles:true,cancelable:true}));
    const afterIgnored=window.__serialWrites.length;
    toggle.checked=false;
    toggle.dispatchEvent(new Event('change',{bubbles:true}));
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}));
    resolve({handled,writes:window.__serialWrites,afterJog,afterIgnored,enabled,disabled:{checked:toggle.checked,label:document.querySelector('#keyboardJogState').textContent,state:window.state.keyboardJogEnabled},directions:KEYBOARD_JOG_DIRECTIONS});
  },100);
})`);
const penKey=await evaluate(`new Promise(async resolve => {
  const wait=ms=>new Promise(r=>setTimeout(r,ms)),press=(options={})=>document.dispatchEvent(new KeyboardEvent('keydown',{key:' ',bubbles:true,cancelable:true,...options}));
  switchTab('serial');
  window.__serialWrites=[];
  window.state.writer={write:async bytes=>{window.__serialWrites.push(new TextDecoder().decode(bytes));setTimeout(()=>handleSerialLine('ok'),5);}};
  setPenDown(false);setKeyboardJogEnabled(false);press();await wait(30);
  const whenOff=window.__serialWrites.length;
  setKeyboardJogEnabled(true);press();await wait(30);press();await wait(30);press({repeat:true});
  window.state.sending=true;press();window.state.sending=false;await wait(30);
  const writes=window.__serialWrites.filter(line=>line!=='?'),expected=[window.state.settings.penDownCommand+'\\n',window.state.settings.penUpCommand+'\\n'];
  setKeyboardJogEnabled(false);
  document.querySelector('#jogFullToggle').click();const full=document.querySelector('#jogSection').getBoundingClientRect().width===document.documentElement.clientWidth;
  document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  resolve({whenOff,writes,expected,full,closed:!document.querySelector('.jog-full')});
})`);
if(penKey.whenOff!==0||JSON.stringify(penKey.writes)!==JSON.stringify(penKey.expected)||!penKey.full||!penKey.closed)throw new Error(`pen key / full JOG mismatch: ${JSON.stringify(penKey)}`);
const jobReload=await evaluate(`(async () => {
  const run=async (profile,jobs)=>{
    applyControllerProfile(profile);
    window.__jobWrites=[];
    window.state.writer={write:async bytes=>{const text=new TextDecoder().decode(bytes);window.__jobWrites.push(text.trim());if(text.endsWith('\\n'))setTimeout(()=>handleSerialLine(/Y-7/.test(text)?'error:soft_limit':'ok'),0);}};
    document.querySelector('#jobList').innerHTML='';jobs.forEach(addJob);
    document.querySelector('#autoReloadBetweenJobs').checked=true;document.querySelector('#jobLoops').value=2;
    renderAutoReloadMarkers();
    await runJobs();
    return {writes:window.__jobWrites.filter(line=>line!=='?'),text:document.querySelector('#jobProgressText').textContent,disabled:document.querySelector('#autoReloadBetweenJobs').disabled,note:!document.querySelector('#jobReloadNote').hidden,markers:document.querySelectorAll('.job-reload-marker').length};
  };
  window.state.library.push({id:'smoke-job',name:'smoke.gcode',gcode:'G90\\nG1 X10 Y10 F1500'});
  const jobs=[{gcodeId:'smoke-job',count:2},{gcodeId:'__reload__',count:1}];
  const helical=await run('rp2350-geek-xl330-helical',jobs);
  const grbl=await run('grbl-fluidnc',jobs);
  window.state.library=window.state.library.filter(x=>x.id!=='smoke-job');window.state.writer=null;
  document.querySelector('#jobList').innerHTML='';document.querySelector('#autoReloadBetweenJobs').checked=false;document.querySelector('#jobLoops').value=1;
  return {helical,grbl};
})()`);
if(jobReload.helical.text!=='完了'||jobReload.helical.writes.join()!==Array(4).fill('G90,G1 X10 Y10 F1500').join()||!jobReload.helical.disabled||!jobReload.helical.note||jobReload.helical.markers)throw new Error(`job reload not skipped: ${JSON.stringify(jobReload.helical)}`);
if(!jobReload.grbl.writes.includes('G1 Y-7 F500')||jobReload.grbl.disabled||jobReload.grbl.note||!jobReload.grbl.markers)throw new Error(`job reload lost on other profiles: ${JSON.stringify(jobReload.grbl)}`);
const sdUpload=await evaluate(`(async () => {
  applyControllerProfile('m5stack-drv8835-planar');
  window.state.settings.serialDestination='sd';
  updateSerialDestinationUi();
  document.querySelector('#sdFilename').value=sanitizeSdFilename('テスト file.gcode');
  window.__sdWrites=[];
  const decoder=new TextDecoder();
  window.state.writer={write:async bytes=>{
    const text=decoder.decode(bytes);
    window.__sdWrites.push(text);
    if(text.endsWith('\\n'))setTimeout(()=>handleSerialLine('ok'),0);
  }};
  await startSdUpload('; keep ? comment\\nG21\\nG1 X1 Y2 F300','テスト file.gcode');
  const m5Ui={
    groupHidden:document.querySelector('#serialDestinationGroup').hidden,
    filenameHidden:document.querySelector('#sdFilenameLabel').hidden,
    startText:document.querySelector('#startSend').textContent,
    filename:document.querySelector('#sdFilename').value
  };
  const profile=window.CONTROLLER_PROFILES['m5stack-drv8835-planar'];
  applyControllerProfile('grbl-fluidnc');
  return {
    writes:window.__sdWrites,
    m5Ui,
    capability:profile.capabilities?.sdUpload,
    busy:window.state.sending,
    uploading:window.state.sdUploading,
    progress:document.querySelector('#sendProgressText').textContent,
    hiddenForGrbl:document.querySelector('#serialDestinationGroup').hidden,
    sanitized:sanitizeSdFilename('日本語 name?.gcode')
  };
})()`);
const sdManagement=await evaluate(`(async () => {
  applyControllerProfile('m5stack-drv8835-planar');
  window.__sdManagerWrites=[];
  let listRound=0;
  const decoder=new TextDecoder();
  window.state.writer={write:async bytes=>{
    const text=decoder.decode(bytes);
    window.__sdManagerWrites.push(text);
    setTimeout(()=>{
      if(text==='M21\\n'){
        handleSerialLine('[MSG:SDMODE active=1]');
      }else if(text==='M20\\n'){
        handleSerialLine('[SDLIST:BEGIN]');
        const files=listRound===0
          ? [['alpha.gcode',120],['beta.nc',2048]]
          : listRound===1
            ? [['renamed.gcode',120],['beta.nc',2048]]
            : [['beta.nc',2048]];
        for(const file of files)handleSerialLine(\`[SDLIST:FILE name=\${file[0]} size=\${file[1]}]\`);
        handleSerialLine(\`[SDLIST:END count=\${files.length}]\`);
        listRound++;
      }else if(text.startsWith('M993 ')){
        handleSerialLine('[MSG:SDFILE renamed from=alpha.gcode to=renamed.gcode]');
      }else if(text.startsWith('M30 ')){
        handleSerialLine('[MSG:SDFILE deleted name=renamed.gcode]');
      }else if(text==='M22\\n'){
        handleSerialLine('[MSG:SDMODE active=0]');
      }
      handleSerialLine('ok');
    },0);
  }};
  document.querySelector('#m5OperationMode').value='sd-manager';
  updateSerialDestinationUi();
  await enterSdManagement();
  const entered={
    active:window.state.sdManagementActive,
    cardHidden:document.querySelector('#sdManager').hidden,
    transferHidden:document.querySelector('#serialTransferControls').hidden,
    files:window.state.sdFiles.map(file=>file.name),
    rows:document.querySelectorAll('.sd-file-row').length
  };
  await renameSdFile('alpha.gcode','renamed.gcode');
  const renamed=window.state.sdFiles.map(file=>file.name);
  window.confirm=()=>true;
  await deleteSdFile('renamed.gcode');
  const deleted=window.state.sdFiles.map(file=>file.name);
  await exitSdManagement();
  stopStatusPolling();
  const exited={active:window.state.sdManagementActive,files:window.state.sdFiles.length};
  applyControllerProfile('grbl-fluidnc');
  return {
    writes:window.__sdManagerWrites,
    entered,renamed,deleted,exited,
    capability:window.CONTROLLER_PROFILES['m5stack-drv8835-planar'].capabilities?.sdManagement,
    hiddenForGrbl:document.querySelector('#serialDestinationGroup').hidden
  };
})()`);
if(pfdbg.planar.length!==1||!pfdbg.planar[0].includes('[MSG:PFDBG END axis=X result=ok]'))throw new Error(`planar PFDBG log mismatch: ${JSON.stringify(pfdbg.planar)}`);
if(pfdbg.grbl.length!==0)throw new Error(`PFDBG leaked into non-planar profile: ${JSON.stringify(pfdbg.grbl)}`);
if(planarProfile.footer!=='M122 P\nM18'||planarProfile.initializeCommand!=='M18\nG21\nG90'||planarProfile.jogAutoDisable!==true||planarProfile.grblFooter!==''||planarProfile.grblJogAutoDisable!==undefined)throw new Error(`profile safety mismatch: ${JSON.stringify(planarProfile)}`);
if(planarJog.stateStep!==40||planarJog.stateFeed!==2400||planarJog.uiStep!=='40'||planarJog.uiFeed!=='2400'||!planarJog.preview.includes('40 F2400'))throw new Error(`planar jog mismatch: ${JSON.stringify(planarJog)}`);
if(drvDebug.length!==1||!drvDebug[0].includes('[MSG:DRV8835 armed=1 outputs=HiZ]'))throw new Error(`DRV8835 debug log mismatch: ${JSON.stringify(drvDebug)}`);
if(drvProfile.header!=='M18\nM281 U1000 D1800 T150 Z0.5\nM980 U1 X100 Y100 H500 A1 C100\nG0 Z1\nM17\nG21\nG90\nG10 L20 P0 X0 Y0 Z1'||drvProfile.footer!=='M122\nM18'||drvProfile.initializeCommand!=='M18\nM281 U1000 D1800 T150 Z0.5\nM980 U1 X100 Y100 H500 A1 C100\nG0 Z1\nG21\nG90'||drvProfile.jogAutoDisable!==false||drvProfile.stateStep!==2.5||drvProfile.stateFeed!==300||drvProfile.uiStep!=='2.5'||drvProfile.uiFeed!=='300')throw new Error(`DRV8835 profile mismatch: ${JSON.stringify(drvProfile)}`);
if(armTelemetry.initial.hidden||armTelemetry.initial.enabled||!armTelemetry.live.enabled||!armTelemetry.live.toggle||armTelemetry.live.j1!=='90.00 deg'||armTelemetry.live.j2!=='180.00 deg'||!armTelemetry.live.j1Status.includes('raw 1024')||!armTelemetry.live.j2Status.includes('raw 2048'))throw new Error(`arm telemetry mismatch: ${JSON.stringify(armTelemetry)}`);
if(armTelemetry.calibrated.j1!=='180.00 deg'||armTelemetry.calibrated.j2!=='180.00 deg'||!armTelemetry.calibrated.saved||armTelemetry.stopped.enabled||armTelemetry.stopped.toggle||JSON.stringify(armTelemetry.writes.filter(line=>line.startsWith('M983')))!==JSON.stringify(['M983 S1\n','M983 S0\n'])||!armTelemetry.hiddenAfterProfileChange||armTelemetry.capability!==true)throw new Error(`arm telemetry lifecycle mismatch: ${JSON.stringify(armTelemetry)}`);
if(!keyboardJog.handled||keyboardJog.afterJog!==1||keyboardJog.afterIgnored!==1||keyboardJog.writes[0]!=="$J=G91 G21 X2.5 F300\n"||!keyboardJog.enabled.checked||keyboardJog.enabled.label!=="ON"||!keyboardJog.enabled.state||keyboardJog.disabled.checked||keyboardJog.disabled.label!=="OFF"||keyboardJog.disabled.state)throw new Error(`keyboard jog mismatch: ${JSON.stringify(keyboardJog)}`);
if(keyboardJog.directions.ArrowUp.axis!=="Y"||keyboardJog.directions.ArrowUp.sign!==-1||keyboardJog.directions.ArrowLeft.axis!=="X"||keyboardJog.directions.ArrowLeft.sign!==1)throw new Error(`keyboard direction mismatch: ${JSON.stringify(keyboardJog.directions)}`);
if(sdUpload.capability!==true||sdUpload.m5Ui.groupHidden||sdUpload.m5Ui.filenameHidden||sdUpload.m5Ui.startText!=='SDカードへ転送'||sdUpload.m5Ui.filename!=='file.gcode'||sdUpload.busy||sdUpload.uploading||!sdUpload.hiddenForGrbl||sdUpload.progress!=='3 / 3 (100%)'||sdUpload.sanitized!=='name.gcode')throw new Error(`SD upload UI mismatch: ${JSON.stringify(sdUpload)}`);
if(JSON.stringify(sdUpload.writes)!==JSON.stringify(['M28 file.gcode\n','; keep ? comment\n','G21\n','G1 X1 Y2 F300\n','M29\n']))throw new Error(`SD upload protocol mismatch: ${JSON.stringify(sdUpload.writes)}`);
if(sdManagement.capability!==true||!sdManagement.entered.active||sdManagement.entered.cardHidden||!sdManagement.entered.transferHidden||sdManagement.entered.rows!==2||JSON.stringify(sdManagement.entered.files)!==JSON.stringify(['alpha.gcode','beta.nc']))throw new Error(`SD management enter mismatch: ${JSON.stringify(sdManagement)}`);
if(JSON.stringify(sdManagement.renamed)!==JSON.stringify(['renamed.gcode','beta.nc'])||JSON.stringify(sdManagement.deleted)!==JSON.stringify(['beta.nc'])||sdManagement.exited.active||sdManagement.exited.files!==0||!sdManagement.hiddenForGrbl)throw new Error(`SD management mutation mismatch: ${JSON.stringify(sdManagement)}`);
if(JSON.stringify(sdManagement.writes)!==JSON.stringify(['M21\n','M20\n','M993 alpha.gcode renamed.gcode\n','M20\n','M30 renamed.gcode\n','M20\n','M22\n']))throw new Error(`SD management protocol mismatch: ${JSON.stringify(sdManagement.writes)}`);
console.log(JSON.stringify({derived,direct,zero,pfdbg,planarProfile,planarJog,drvDebug,drvProfile,armTelemetry,keyboardJog,sdUpload,sdManagement,exceptions},null,2));socket.close();

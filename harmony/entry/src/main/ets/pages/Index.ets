import web_webview from '@ohos.web.webview';
import preferences from '@ohos.data.preferences';
import promptAction from '@ohos.promptAction';

@Entry
@Component
struct Index {
  controller: web_webview.WebviewController = new web_webview.WebviewController();
  @State server: string = '';
  @State draft: string = '';
  @State connected: boolean = false;
  @State progress: number = 0;

  async aboutToAppear(): Promise<void> {
    const pref = await preferences.getPreferences(getContext(this), 'loom');
    const saved = (await pref.get('server', '')) as string;
    if (saved.length > 0) {
      this.server = saved;
      this.connected = true;
    }
  }

  normalize(input: string): string {
    let s: string = input.trim();
    if (!s.startsWith('http://') && !s.startsWith('https://')) {
      s = 'http://' + s;
    }
    while (s.endsWith('/')) {
      s = s.substring(0, s.length - 1);
    }
    return s;
  }

  async connect(): Promise<void> {
    const url: string = this.normalize(this.draft);
    if (url.length < 10) {
      promptAction.showToast({ message: '请填写完整地址，例如 http://192.168.1.10:8123' });
      return;
    }
    const pref = await preferences.getPreferences(getContext(this), 'loom');
    await pref.put('server', url);
    await pref.flush();
    this.server = url;
    this.connected = true;
  }

  @Builder
  SetupPage() {
    Column({ space: 14 }) {
      Image($r('app.media.app_icon')).width(72).height(72).borderRadius(20)
      Text('Loom 工作台').fontSize(26).fontWeight(FontWeight.Bold).fontColor('#191815')
      Text('先在电脑或服务器上运行 run.sh，\n再用手机连接同一个网络下的地址')
        .fontSize(13).fontColor('#8A8478').textAlign(TextAlign.Center).lineHeight(22)
      TextInput({ placeholder: 'http://192.168.1.10:8123', text: this.draft })
        .height(50).borderRadius(14).backgroundColor('#FFFFFF')
        .borderWidth(1).borderColor('#E7E3DA')
        .onChange((v: string) => { this.draft = v; })
        .margin({ top: 14 })
      Button('连接').width('100%').height(46).borderRadius(14)
        .backgroundColor('#4A44D6').fontColor('#FFFFFF')
        .onClick(() => { this.connect(); })
      Text('连接后可在右上角菜单里更换服务器').fontSize(11).fontColor('#8A8478')
    }
    .width('100%').height('100%').justifyContent(FlexAlign.Center)
    .padding({ left: 28, right: 28 }).backgroundColor('#F5F4F0')
  }

  build() {
    Stack() {
      if (this.connected) {
        Column() {
          if (this.progress < 100) {
            Progress({ value: this.progress, total: 100, type: ProgressType.Linear })
              .width('100%').height(2).color('#4A44D6')
          }
          Web({ src: this.server, controller: this.controller })
            .width('100%').layoutWeight(1)
            .javaScriptAccess(true)
            .domStorageAccess(true)
            .fileAccess(true)
            .mixedMode(MixedMode.All)
            .onProgressChange((e) => { this.progress = e.newProgress; })
        }.width('100%').height('100%')
      } else {
        this.SetupPage()
      }
    }
    .width('100%').height('100%')
  }
}

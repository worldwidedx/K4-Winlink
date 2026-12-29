// Non-interactive test. Exercise the installed production worker without arming TX.
#define K4_WINLINK_MAINT_TEST
#include "panel.h"
#include "fnapp.h"
#include <cstdio>

// A plain QPushButton would use the stylesheet's white text at both sizes.
static bool checkLabel(QWidget &key, QPushButton &action) {
    auto ink = [&](int pixels, QColor color) {
        QFont f = key.font();
        f.setPixelSize(pixels);
        key.setProperty("actionFont",f);
        key.setProperty("actionColor",color);
        QImage image(action.size(),QImage::Format_RGB32);
        image.fill(Qt::black);
        action.render(&image);
        QRect bounds,setup;
        for(int y=0;y<image.height();++y)
            for(int x=0;x<image.width();++x){
                if(image.pixel(x,y)==color.rgb()) bounds |= QRect(x,y,1,1);
                if(image.pixel(x,y)==qRgb(255,196,0)) setup |= QRect(x,y,1,1);
            }
        if(!setup.isEmpty() || qAbs(bounds.center().y()-action.rect().center().y())>4)return QRect();
        return bounds;
    };
    auto small=ink(15,Qt::red);
    auto large=ink(24,Qt::green);
    qInfo()<<"Winlink label bounds at two factory sizes and colors"<<small<<large;
    return action.text()=="Winlink" && !small.isEmpty() && large.height()>small.height()
        && large.width()>small.width() && action.rect().contains(large)
        && qAbs(large.center().x()-action.rect().center().x())<=3;
}

// A long press must wait for release and open the same mailbox as a tap.
// Only run this test with Winlink closed and an existing mailbox.
static bool checkFn(QWidget &host,QWidget &tray,QPushButton &action){
    auto wait=[](int ms){
        QEventLoop loop;
        QTimer::singleShot(ms,&loop,&QEventLoop::quit);
        loop.exec();
        QCoreApplication::sendPostedEvents(nullptr,QEvent::DeferredDelete);
    };
    auto find=[&](QString text)->QPushButton*{
        for(auto b:host.findChildren<QPushButton*>())
            if(b->isVisible() && b->text().startsWith(text))return b;
        return nullptr;
    };
    auto touch=[&](bool down){
        QMouseEvent e(down?QEvent::MouseButtonPress:QEvent::MouseButtonRelease,
                      action.rect().center(),Qt::LeftButton,down?Qt::LeftButton:Qt::NoButton,Qt::NoModifier);
        QApplication::sendEvent(&action,&e);
    };
    QPushButton toggle(&host);
    toggle.setObjectName("b_FN");
    QObject::connect(&toggle,&QPushButton::clicked,&tray,&QWidget::show);
    touch(true);wait(720);
    if(find("Station Setup") || find("Send / Receive"))return false;
    touch(false);wait(120);
    auto readyBack=[&]{
        for(int i=0;i<40 && find("Back") && !find("Back")->isEnabled();++i)wait(75);
        return find("Back");
    };
    if(!readyBack() || !find("Send / Receive") || !find("SETUP") || find("Station Setup"))return false;
    find("SETUP")->click();wait(120);
    auto back=readyBack();
    if(!back || !find("Station Setup") || !find("Remote Password") || !find("TX Audio Calibration") || !find("ARDOP")
       || find("Send / Receive") || find("Exit"))return false;
    back->click();wait(120);
    if(!find("Send / Receive") || !find("SETUP") || !readyBack())return false;
    tray.hide();find("Back")->click();wait(120);
    if(!tray.isVisible() || find("Station Setup"))return false;
    touch(true);wait(60);touch(false);wait(120);
    if(!find("Send / Receive") || !find("SETUP") || find("Station Setup") || find("Exit") || !readyBack())return false;
    find("Back")->click();wait(120);
    if(find("Send / Receive") || !tray.isVisible())return false;
    touch(true);tray.hide();wait(700);tray.show();wait(80);
    if(find("Station Setup") || find("Send / Receive"))return false;
    qInfo()<<"Single-action Winlink key, header SETUP, Back to mailbox and return to Fn passed";
    return true;
}

int main(int argc, char **argv) {
    if(qgetenv("QT_QPA_PLATFORM")!="offscreen")return 2;
    QApplication app(argc,argv);
    if(app.platformName()!="offscreen")return 3;
    // Opt-in on the bench only. This action changes VFO A in receive.
    const bool receiveRestore=app.arguments().contains("--rx-restore-7090000");
    if(receiveRestore && (argc<2 || app.arguments().contains("--sandbox") ||
       app.arguments().contains("--no-rx")))return 133;
    if(argc>1){
        QPluginLoader loader(QString::fromLocal8Bit(argv[1]));
        auto plugin=qobject_cast<K4FnApp*>(loader.instance());
        if(!plugin){qWarning()<<loader.errorString();return 14;}
        QWidget host;
        host.resize(1024,600);
        QWidget tray(&host);tray.resize(250,60);
        QPushButton key(&tray);
        key.hide();
        key.setStyleSheet("background:black;color:white;border:1px solid gray");
        auto font=key.font();font.setBold(true);key.setFont(font);
        auto action=qobject_cast<QPushButton*>(plugin->createButton(&tray,&tray,&key,1));
        if(!action)return 15;
        action->resize(140,60);
        host.show();app.processEvents();
        if(!checkLabel(key,*action))return 17;
        action->resize(113,58);
        font.setPixelSize(18);
        key.setProperty("actionFont",font);
        key.setProperty("actionColor",QColor(Qt::white));
        if(app.arguments().contains("--captures")){
            if(!action->grab().save(QDir::home().filePath("winlink-fn.png")))return 65;
        }
        if(app.arguments().contains("--button-only"))return 0;
        if(app.arguments().contains("--fn-only")){
            if(app.arguments().contains("--sandbox") || !QFileInfo::exists("/var/local/k4-pat/panel/mail.json"))return 66;
            return checkFn(host,tray,*action)?0:67;
        }
        if(!app.arguments().contains("--sandbox") && !receiveRestore){
        action->click();app.processEvents();
        bool found=false;
        for(auto b:host.findChildren<QPushButton*>())
            if(b->isVisible() && b->text().startsWith("Send / Receive"))found=true;
        if(!found)return 16;
        qInfo()<<"Fn Winlink opened the native mailbox offscreen";
        }
    }
    QTemporaryDir test;
    if(!test.isValid())return 4;
    for(auto name:QStringList{"engine","panel","attachments"}){
        auto dir=test.path()+"/"+name;
        if(!QDir().mkdir(dir) || !QFile::setPermissions(dir,QFileDevice::ReadOwner|QFileDevice::WriteOwner|QFileDevice::ExeOwner))return 18;
    }
    auto engine=app.arguments().contains("--sandbox")?QDir::current().filePath("k4-engine"):QString("/opt/k4-pat/k4-engine");
    Panel p(test.path()+"/panel","/opt/k4-pat/transfer.py",nullptr,true,engine);
    if(!p.db.error.isEmpty() || !p.db.rows("Messages").isEmpty())return 5;
    if(!str(p.db.state,"call").isEmpty() || !str(p.db.state,"grid").isEmpty())return 51;
    // Synthetic readbacks and TEST events only. Never send the test credential to the radio.
    auto productionScript=p.sessionScript;
    p.sessionScript=test.path()+"/fixture.py";
    QFile fixture(p.sessionScript);
    if(!fixture.open(QIODevice::WriteOnly))return 52;
    fixture.write(R"PY(import json,sys,pathlib,time
q=json.loads(input())
folder=pathlib.Path(__file__).parent
calband=folder/"calband"
bands={"80m":3591000,"40m":7074000,"20m":14250000}
if q["action"]=="prepareData":
    current=calband.read_text() if calband.exists() else "80m"
    if "band" in q:
        assert q["expected"]==bands[current]
    active=q.get("band",current)
    calband.write_text(active)
    print(json.dumps(dict(result=dict(dial=bands[active],band=active))))
elif q["action"]=="radioStatus" and not q["dial"] and calband.exists() and calband.read_text()!="40m":
    active=calband.read_text()
    print(json.dumps(dict(result=dict(ready=True,band=active,dial=bands[active],dataA=True,
        calibration="missing",detail="No measured calibration saved for "+active))))
elif (folder/"restore").exists():
    dial=folder/"restore"
    assert q["dial"]==7090000
    if q["action"]=="tune":
        assert q["mode"]=="ARDOP" and q["target"]=="KO0OOO" and q["bandwidth"]=="500MAX"
        if dial.read_text()=="3591000" and q.get("sameBand"):
            print(json.dumps(dict(result=dict(held=True,dial=3591000,band="80m"))))
            sys.exit(0)
        assert dial.read_text()==("7100500" if q.get("sameBand") else "3591000")
        dial.write_text(str(q["dial"]))
    else:
        assert q["action"]=="radioStatus"
    print(json.dumps(dict(result=dict(ready=int(dial.read_text())==q["dial"],dial=int(dial.read_text()),band="40m"))))
elif q["action"]=="stations" and q["mode"]=="VARA HF":
    print(json.dumps(dict(result=dict(stations=[dict(call="N0VHF",dial=14101200,bw="2300",km=125,bearing=90)]))))
elif q["action"]=="stations":
    assert q["mode"]=="ARDOP"
    if (folder/"refreshed").exists():
        print(json.dumps(dict(error="Directory unavailable")))
    else:
        (folder/"refreshed").touch()
        print(json.dumps(dict(result=dict(stations=[
            dict(call="N0NEW",dial=7063500,bw="500",km=200,bearing=50),
            dict(call="N0XYZ",dial=7098500,bw="500",km=315,bearing=60),
            dict(call="N0T326",dial=14130600,bw="2000",km=641,bearing=326)]))))
elif q["action"]=="tune" and (folder/"abort").exists():
    raise AssertionError("Returning from Abort must not tune")
elif q["action"]=="tune" and (folder/"switch").exists():
    assert (q["mode"],q["target"],q["dial"],q["bandwidth"]) in [
        ("ARDOP","KO0OOO",7090000,"500MAX"),("ARDOP","N0XYZ",7098500,"500MAX"),
        ("VARA HF","AJ7C",7100500,"2750")]
    with (folder/"switch").open("a") as log:log.write(q["target"]+"\n")
    if (folder/"refuse").exists() and q["target"]=="KO0OOO":
        print(json.dumps(dict(error="VFO A reads 7100500 Hz. Could not confirm 7090000 Hz.")))
    else:
        print(json.dumps(dict(result=dict(dial=q["dial"],band="40m"))))
elif q["action"]=="tune" and q.get("mode")=="VARA HF":
    assert q["dial"]==14101200 and q["target"]=="N0VHF" and q["bandwidth"]=="2300"
    print(json.dumps(dict(result=dict(dial=q["dial"],band="20m"))))
elif q["action"]=="tune":
    assert q["mode"]=="ARDOP" and set(q)-{"sameBand"}=={"action","mode","dial","target","bandwidth","call","grid"}
    assert (q["target"],q["dial"],q["bandwidth"]) in [("N0XYZ",7098500,"500MAX"),("N0T326",14130600,"2000MAX")]
    with (folder/"tuning").open("a") as log:log.write("tune\n")
    print(json.dumps(dict(result=dict(dial=q["dial"],band="40m" if q["dial"]==7098500 else "20m"))))
elif q.get("mode")=="Telnet":
    assert q["target"]=="CMS" and q["confirm"]=="INTERNET" and q["action"]=="connect"
    assert not (set(q) & {"dial","bandwidth","cwId","wave","connectRequests"})
    assert q.get("password") or q.get("useSaved")
    print(json.dumps(dict(result=dict(status="Telnet request passed"))))
elif q["action"]=="connect" and (folder/"abort").exists():
    flag=folder/"abort"
    print(json.dumps(dict(progress="Simulated session")),flush=True)
    assert next(line for line in sys.stdin if line!="ping\n")=="stop\n"
    if flag.read_text()=="early":
        print(json.dumps(dict(error="Aborted")),flush=True)
    else:
        print(json.dumps(dict(result=dict(commit=True,mode=q["mode"],station=q["target"],
              status="Aborted",sent=[],inbox=[]))),flush=True)
        assert next(line for line in sys.stdin if line!="ping\n")=="commit\n"
    time.sleep(.12)
    flag.write_text("finished")
elif q["action"]=="connect" and q["mode"]=="VARA HF":
    assert q["target"]=="N0VHF" and q["useSaved"] and q["wave"]=="Legacy"
    assert q["bandwidth"]=="2300" and q["cwId"] is False and q["connectRequests"]==4
    print(json.dumps(dict(result=dict(status="VARA HF request passed"))))
elif q["action"]=="connect":
    assert q["connectRequests"]==5 and q["target"]=="N0XYZ" and q["useSaved"]
    assert q["cwId"] is False
    print(json.dumps(dict(result=dict(status="Fixture received five-call limit"))))
elif q["action"]=="radioStatus" and q["dial"]==7090000:
    print(json.dumps(dict(result=dict(ready=True,dial=7090000,band="40m"))))
elif q["action"]=="radioStatus" and q["dial"]==14101200:
    assert "wave" not in q
    print(json.dumps(dict(result=dict(ready=True,dial=q["dial"],band="20m"))))
elif q["action"]=="radioStatus":
    ok=(folder/"matched").exists()
    ready=ok or not q["dial"]
    print(json.dumps(dict(result=dict(ready=ready,dial=7098500 if ok and q["dial"] else 7074000,band="40m",dataA=True,
          reason="" if ready else "Tune VFO A to 7098500 Hz. Run 40m TX Audio Calibration in Winlink Setup.",
          detail="Measured calibration matches 40m" if ok else "No measured calibration saved for 40m",
          calibration="measured" if ok else "missing"))))
elif q["action"]=="calibrate" and q["confirm"]=="K4 TEST" and q["dial"]==7074000:
    print(json.dumps(dict(progress="Measuring K4 ALC in TEST",alc=6)),flush=True)
    if (folder/"stop").exists():
        for line in sys.stdin:
            if line.strip()=="stop":break
        print(json.dumps(dict(error="Aborted")))
    else:
        (folder/"matched").touch()
        print(json.dumps(dict(result=dict(status="40m measured calibration saved.",alc=7))))
)PY");
    fixture.close();
    auto state=p.db.state;
    state["call"]="N0ABC";state["grid"]="CN87";state["remote"]="N0XYZ";state["dial"]="7098500";state["bw"]="500";
    Rows directory{Obj{{"call","N0XYZ"},{"dial",7098500},{"bw","500"},{"km",315},{"bearing",60}}};
    for(int i=1;i<=490;++i)directory.append(Obj{{"call",QString("N0T%1").arg(i==400?326:i)},{"dial",14098000+i*100},
        {"bw","2000"},{"km",315+i},{"bearing",i%360}});
    state["gateways"]=directory;
    Obj sample=mail("Outbox","N0ABC","N0XYZ","Mailbox test","Offline validation");
    state["Messages"]=Rows{sample};if(!p.db.save(state))return 6;
    p.home();p.show();
    // Check actual widget and touch bounds after layout, including child
    // overlays. Item widgets scroll inside an already checked viewport.
    int layoutChecks=0;
    bool bezelOk=true;
    auto checkBounds=[&]{
        const QRect safe(22,36,980,540);
        ++layoutChecks;
        for(auto w:p.page->findChildren<QWidget*>()){
            if(!w->isVisible() || !w->width() || !w->height())continue;
            if(!(qobject_cast<QAbstractButton*>(w) || qobject_cast<QLabel*>(w) ||
                 qobject_cast<QAbstractSpinBox*>(w) || qobject_cast<QAbstractScrollArea*>(w) ||
                 qobject_cast<QLineEdit*>(w) || qobject_cast<QComboBox*>(w) ||
                 qobject_cast<QProgressBar*>(w)))continue;
            QRect bounds(w->mapTo(&p,QPoint()),w->size());
            auto parent=w->parentWidget();
            bool clipped=false;
            while(parent && parent!=p.page && !qobject_cast<QAbstractScrollArea*>(parent)){
                if(!QRect(parent->mapTo(&p,QPoint()),parent->size()).contains(bounds))clipped=true;
                parent=parent->parentWidget();
            }
            if(parent!=p.page)continue;
            if(clipped || !safe.contains(bounds)){
                bezelOk=false;
                qWarning()<<"Outside LCD safe area"<<layoutChecks<<w<<bounds<<"clipped"<<clipped
                          <<(qobject_cast<QAbstractButton*>(w)?w->property("text"):w->property("role"));
            }
        }
    };
    auto settle=[&](int limit=40000){
        QElapsedTimer t;t.start();
        do {
            app.processEvents();
            QCoreApplication::sendPostedEvents(nullptr,QEvent::DeferredDelete);
            QThread::msleep(10);
        }while((p.busy||t.elapsed()<100) && t.elapsed()<limit);
        // The worker can finish on the last pass and create a page. Let Qt
        // show its children and apply the layout before checking geometry.
        for(int i=0;i<3;++i)app.processEvents();
        if(!p.busy)checkBounds();
        return !p.busy;
    };
    auto click=[&](const QString &name){
        for(auto b:p.page->findChildren<QPushButton*>())
            if(b->isVisible() && b->isEnabled() && b->text().startsWith(name)) {b->click();return settle();}
        return false;
    };
    auto checkPopups=[&]{
        for(auto field:p.page->findChildren<QComboBox*>()){
            if(!field->isVisible() || !field->isEnabled())continue;
            field->showPopup();
            app.processEvents();
            auto popup=field->view()->window();
            auto bounds=popup->frameGeometry().translated(-p.mapToGlobal(QPoint()));
            if(!popup->isVisible() || !QRect(22,36,980,540).contains(bounds)){
                qWarning()<<"Dropdown outside LCD safe area"<<bounds;
                bezelOk=false;
            }
            field->hidePopup();
            app.processEvents();
        }
    };
    auto output=[&]{
        auto l=p.page->findChild<QPlainTextEdit*>();
        QString text=l?l->toPlainText():"";
        qInfo().noquote()<<text;
        return text;
    };
    auto password=[&]()->QLineEdit*{
        for(auto field:p.page->findChildren<QLineEdit*>())
            if(field->echoMode()==QLineEdit::Password)return field;
        return nullptr;
    };
    auto saved=[&]{return p.db.request({{"op","status"},{"call","N0ABC"}})["saved"].toBool();};
    auto checkEye=[&](QWidget *scope,QLineEdit *field) {
        auto eye=scope->findChild<QPushButton*>("passwordVisibility");
        if(!eye || !field || !eye->isEnabled() || !eye->isVisible() || eye->icon().isNull() ||
           eye->width()<44 || eye->height()<44 || eye->isChecked() || eye->text()!="Show")return false;
        QString before=field->text();
        if(before.isEmpty() || field->displayText()==before)return false;
        field->setCursorPosition(2);
        eye->click();
        if(eye->text()!="Hide" || field->displayText()!=before || field->cursorPosition()!=2)return false;
        eye->click();
        if(field->echoMode()!=QLineEdit::Password || field->displayText()==before ||
           field->text()!=before || field->cursorPosition()!=2)return false;
        eye->click();
        auto timer=eye->findChild<QTimer*>();
        if(!timer || !timer->isActive() || timer->interval()!=20000)return false;
        timer->start(1);
        settle();
        timer->setInterval(20000);
        return field->echoMode()==QLineEdit::Password && !eye->isChecked() && field->text()==before;
    };
    // Test the rendered indicator, not just the underlying checked property.
    auto checkBox=[&](const QString &screen){
        auto box=p.page->findChild<QCheckBox*>();
        if(!box || !box->isVisible() || box->height()<44 || box->isChecked())return false;
        for(bool checked:{false,true}){
            if(checked){box->click();settle();}
            if(box->isChecked()!=checked)return false;
            auto image=box->grab().toImage();
            if(image.width()<36 || image.height()<34)return false;
            int light=0,ink=0;
            const int y0=(image.height()-34)/2;
            for(int y=0;y<34;++y)for(int x=0;x<34;++x){
                int luma=qGray(image.pixel(x,y0+y));
                if(luma>155)++light;
                if(x>=6 && x<=28 && y>=6 && y<=27 && luma<60)++ink;
            }
            qInfo()<<screen<<"checked"<<checked<<"bright pixels"<<light<<"dark interior"<<ink;
            if(checked ? (light<820 || ink<75 || ink>175) : (light<250 || ink<450))return false;
            if(app.arguments().contains("--sandbox") && app.arguments().contains("--captures")){
                auto path=QDir::home().filePath(screen+(checked?"-on.png":"-off.png"));
                if(!p.grab().save(path))return false;
            }
        }
        return true;
    };
    auto capture=[&](QString name){
        checkBounds();
        return !app.arguments().contains("--sandbox") || !app.arguments().contains("--captures") ||
               p.grab().save(QDir::home().filePath(name+".png"));
    };
    auto enabledKey=[&](QString name){
        for(auto b:p.page->findChildren<QPushButton*>())
            if(b->isVisible() && b->text().startsWith(name))return b->isEnabled();
        return false;
    };
    auto waitFor=[&](QString name){
        for(int n=0;n<40;++n){
            if(enabledKey(name))return true;
            app.processEvents();QThread::msleep(60);
        }
        return false;
    };
    // Check actual geometry after Qt layout and style application.
    auto headerBack=[&]{
        auto back=p.page->findChild<QPushButton*>("k4SetupBack");
        if(!back || back->geometry()!=QRect(22,36,113,54)){
            qWarning()<<"Expected Back in upper left, got"<<back<<(back?back->geometry():QRect());
            capture("back-layout");
        }
        int backs=0;
        for(auto b:p.page->findChildren<QPushButton*>())if(b->isVisible() && b->text()=="Back")++backs;
        return backs==1 && back && back->isVisible() && back->isEnabled() && back->text()=="Back" &&
               back->geometry()==QRect(22,36,113,54) && !enabledKey("Exit");
    };
    auto headerKeys=[&]{
        auto key=p.page->findChild<QPushButton*>("k4WinlinkSetup");
        if(!headerBack() || !key || !key->isVisible() || !key->isEnabled() || key->text()!="SETUP" ||
           key->geometry()!=QRect(p.page->width()-22-113,36,113,54))return false;
        for(auto b:p.page->findChildren<QPushButton*>()){
            if(!b->isVisible() || !b->text().startsWith("Send / Receive"))continue;
            const int gap=p.page->height()-b->geometry().bottom()-1;
            if(gap!=24){
                qWarning()<<"Unexpected bottom clearance"<<gap;
                return false;
            }
        }
        QLabel *mode=nullptr,*station=nullptr;
        for(auto l:p.page->findChildren<QLabel*>()){
            if(!l->isVisible() || qAbs(l->geometry().center().y()-key->geometry().center().y())>2)continue;
            if(l->text().startsWith("PAT   •"))mode=l;
            if(l->text()=="    "+str(p.db.state,"call")+"   "+str(p.db.state,"grid"))station=l;
        }
        return mode && station && mode->geometry().right()<station->x() &&
               station->geometry().right()+1+8==key->x();
    };
    auto openSetup=[&]{
        return headerKeys() && click("SETUP") && headerBack() && enabledKey("Station Setup") &&
               !enabledKey("SETUP") && !enabledKey("Send / Receive");
    };
    auto openMailbox=[&]{
        if(!p.isVisible()){p.home();p.show();}
        return settle() && headerKeys() && enabledKey("Send / Receive") && !enabledKey("Setup");
    };
    {
        auto empty=state;
        empty["call"]="";empty["grid"]="";empty["Messages"]=Rows{};
        if(!p.db.save(empty) || !click("Send / Receive") || !enabledKey("Station Setup") ||
           !click("Back") || !headerKeys() || !p.db.save(state))return 172;
    }
    // Fresh launch with an unchanged stored gateway and a VFO left on VARA.
    // Do not tap the station, change modes or press the manual Tune button.
    {
        auto stored=state;
        stored["mode"]="ARDOP";stored["gatewayBand"]="40 m";
        stored["remote"]="KO0OOO";stored["dial"]="7090000";stored["bw"]="500";
        stored["vara.remote"]="AJ7C";stored["vara.dial"]="7100500";stored["vara.bw"]="2750";
        stored["gateways"]=Rows{directory.at(0),Obj{{"call","KO0OOO"},{"dial",7090000},{"bw","500"}}};
        stored["Messages"]=Rows{};
        if(!p.db.save(stored) || !settle() || !click("Back"))return 134;
        p.db.state=p.db.request({{"op","open"}})["mail"].toObject();
        QFile simulated(test.path()+"/restore");
        if(receiveRestore)p.sessionScript=productionScript;
        else{
            if(!simulated.open(QIODevice::WriteOnly) || simulated.write("7100500")!=7)return 135;
            simulated.close();
        }
        if(!openMailbox() || !click("Send / Receive") || !headerKeys())return 136;
        auto shows=[&](const QString &text){
            for(auto l:p.page->findChildren<QLabel*>())if(l->text().contains(text))return true;
            return false;
        };
        if(!shows("Dial confirmed") || !shows("7.090000 MHz")){
            for(auto l:p.page->findChildren<QLabel*>())qInfo()<<l->text();
            return 137;
        }
        if(!click("Review connection"))return 138;
        for(int i=0;i<40 && !shows("7.090000 MHz");++i)settle();
        if(!shows("7.090000 MHz") || !shows("KO0OOO") || enabledKey("Transmit"))return 139;
        if(app.arguments().contains("--captures") &&
           !p.grab().save(QDir::home().filePath(receiveRestore?"receive-restore.png":"fixture-restore.png")))return 140;
        qInfo()<<"Reopened saved KO0OOO, Send / Receive automatically tuned to 7090000 Hz, Review confirmed VFO A"
               <<(receiveRestore?"live receiver":"fixture");
        if(receiveRestore)return 0;
        if(!click("Cancel") || !click("Back") || !click("Logs") || !headerKeys() ||
           !openSetup() || !click("Back") || p.kind!="Logs" || !headerKeys() ||
           !capture("logs-back") || !click("Mailbox") || !headerBack() ||
           !simulated.open(QIODevice::WriteOnly) || simulated.write("3591000")!=7)return 160;
        simulated.close();
        if(!click("Send / Receive") || !shows("Tap the gateway to change bands.") ||
           !shows("3.591000 MHz") || !capture("held-band"))return 161;
        auto directoryList=p.page->findChild<QListWidget*>();
        if(!directoryList || !directoryList->currentItem())return 162;
        directoryList->itemClicked(directoryList->currentItem());
        if(!settle() || !shows("Dial confirmed") || !shows("7.090000 MHz"))return 163;
        qInfo()<<"Back button placement and explicit cross-band gateway selection passed";
        if(!simulated.remove() || !p.db.save(state))return 141;
        p.home();settle();
    }
    // A real panel worker and a synthetic delivery. No live mailbox access.
    auto sender=QString("SMTP:field.operations@example.org");
    auto email=mail("Inbox",sender,"N0ABC","Re: Winlink delivery check","Return message");
    auto hf=mail("Inbox","N0XYZ","N0ABC","40 m propagation report","Signal report");
    auto attachment=mail("Inbox","SMTP:netcontrol@example.org","N0ABC","Evening net schedule","See attached");
    attachment["files"]=Rows{Obj{{"name","schedule.txt"},{"data","YWJj"}}};
    auto longMail=mail("Inbox","SMTP:"+QString(90,'x')+"@example.org","N0ABC",QString("Operations report ").repeated(8),"Long fields");
    Obj delivery{{"inbox",Rows{hf,email,attachment,longMail}},{"status","Exchange complete"},{"station","N0XYZ"}};
    QString deliveryStatus;
    if(!p.commitPat(delivery,{},deliveryStatus))return 110;
    p.home();settle();
    auto header=[&](int row,QString role)->QLabel*{
        auto list=p.page->findChild<QListWidget*>();
        if(!list || !list->item(row))return nullptr;
        auto widget=list->itemWidget(list->item(row));
        if(widget)for(auto l:widget->findChildren<QLabel*>())
            if(l->property("role")==role && l->isVisible())return l;
        return nullptr;
    };
    auto inbox=p.page->findChild<QListWidget*>();
    auto subject=header(1,"unreadSubject"),address=header(1,"inboxSender");
    if(!capture("inbox-unread"))return 116;
    if(subject && address)qInfo()<<"Inbox subject and sender (height, font height, px, bold)"
        <<subject->height()<<subject->fontMetrics().height()<<subject->font().pixelSize()<<subject->font().bold()
        <<address->height()<<address->fontMetrics().height()<<address->font().pixelSize()<<address->font().bold();
    if(!inbox || inbox->count()!=4 || !subject || !subject->font().bold() || !address ||
       address->text()!=sender || address->font().pixelSize()!=16 || address->font().bold() ||
       subject->height()<subject->fontMetrics().height() || address->height()<address->fontMetrics().height())return 111;
    inbox->setCurrentRow(1);settle();
    if(p.db.rows("Messages").at(1).toObject()["read"].toBool())return 112;
    inbox->itemClicked(inbox->item(1));settle();
    if(!click("Back") || !click("Back"))return 113;
    p.db.state=p.db.request({{"op","open"}})["mail"].toObject();
    if(!openMailbox() || !header(0,"unreadSubject") || !header(2,"unreadSubject") ||
       !header(1,"readSubject") || header(1,"readSubject")->font().bold() ||
       !capture("inbox-read"))return 114;
    {
        auto before=p.db.state;
        auto openRow=[&](int n){
            auto list=p.page->findChild<QListWidget*>();
            if(!list || !list->item(n))return false;
            list->itemClicked(list->item(n));return settle();
        };
        auto contents=[&](QString name){return subset(p.db.rows("Messages"),name);};
        if(!openRow(2) || !click("Move to Trash") || enabledKey("Delete Permanently") ||
           !capture("trash-move") || !click("Cancel") || contents("Inbox").size()!=4 ||
           !openRow(2) || !click("Move to Trash") || !click("Move to Trash"))return 165;
        p.db.state=p.db.request({{"op","open"}})["mail"].toObject();
        if(contents("Trash").size()!=1 || contents("Inbox").size()!=3 ||
           p.db.preview("Messages",Rows{attachment}).duplicates!=1 ||
           !click("Trash") || !openRow(0) || !headerBack() || !capture("trash-message") ||
           !click("Restore to Inbox") || !contents("Trash").isEmpty())return 166;
        auto restored=contents("Inbox").at(2).toObject();
        if(restored["files"]!=attachment["files"] || !restored["read"].toBool() ||
           restored.contains("trashFrom") || !click("Outbox") || !openRow(0) ||
           !click("Move to Trash") || !click("Move to Trash") || !contents("Outbox").isEmpty() ||
           !click("Trash") || !openRow(0) || !click("Restore to Drafts") ||
           !contents("Outbox").isEmpty() || contents("Drafts").size()!=1)return 167;
        if(!click("Inbox") || !click("Manage") || !click("Move Inbox to Trash") ||
           !click("Move to Trash") || !click("Manage") || !click("Move All Messages to Trash") ||
           !click("Move to Trash") || contents("Trash").size()!=5 || !click("Trash") ||
           !openRow(0) || !click("Delete Permanently") || !click("Cancel") || contents("Trash").size()!=5 ||
           !openRow(0) || !click("Delete Permanently") || !click("Delete Permanently") ||
           contents("Trash").size()!=4 || !click("Manage") || !click("Empty Trash") ||
           !capture("trash-empty") || !click("Delete Permanently") || !p.db.rows("Messages").isEmpty() ||
           p.db.state["Logs"]!=before["Logs"] || !p.db.save(before))return 168;
        // Exercise the direct button with active mail still outside Trash.
        auto mixed=before,expected=before;
        auto original=before["Messages"].toArray();
        auto selected=Rows{hf,attachment};
        mixed["Messages"]=Store::moveTrash(original,selected,false);
        expected["Messages"]=Store::without(original,selected);
        if(!p.db.save(mixed))return 188;
        p.folder="Trash";p.home();
        if(!settle() || contents("Trash").size()!=2 || !capture("trash-delete-all") ||
           !click("Delete All") || !capture("trash-delete-confirm") || !click("Cancel") ||
           p.db.state!=mixed || !click("Delete All") || !click("Delete Permanently") ||
           enabledKey("Delete All") || !capture("trash-after-delete") ||
           p.db.request({{"op","open"}})["mail"].toObject()!=expected ||
           !click("Logs") || enabledKey("Delete All") || !click("Mailbox") ||
           !click("Inbox") || enabledKey("Delete All") || !p.db.save(before))return 189;
        qInfo()<<"Trash Delete All: cancel, two messages, disabled when empty, other mail and logs preserved";
        p.folder="Inbox";p.home();settle();
        qInfo()<<"Trash, persistent restore, Outbox to Drafts, duplicate recovery, attachments and selective purge passed";
    }
    auto changed=email;changed["body"]="Different";
    if(p.db.preview("Messages",Rows{changed}).conflicts!=1 ||
       !p.commitPat(delivery,{},deliveryStatus) || p.db.rows("Messages").size()!=5 ||
       !p.db.rows("Messages").at(1).toObject()["read"].toBool() ||
       !p.db.save(state))return 115;
    p.home();
    qInfo()<<"Inbox unread and read weights, SMTP size, durable open and duplicate recovery passed";
    if(!settle() || !click("Compose"))return 117;
    auto fields=p.page->findChildren<QLineEdit*>();
    auto message=p.page->findChild<QPlainTextEdit*>();
    QList<QPushButton*> editKeys;
    for(auto b:p.page->findChildren<QPushButton*>())if(b->text()=="Keys")editKeys.append(b);
    if(fields.size()!=3 || editKeys.size()!=3 || !message)return 118;
    auto typeKeys=[&](QStringList names){
        auto overlay=p.page->findChild<QWidget*>("composeKeyboard");
        if(!overlay || !overlay->isVisible())return false;
        for(auto name:names){
            QPushButton *key=nullptr;
            for(auto b:overlay->findChildren<QPushButton*>()){
                if(!b->isVisible())continue;
                if(b->height()<44 || b->width()<44 ||
                   b->fontMetrics().horizontalAdvance(b->text())+8>b->width())return false;
                if(b->isEnabled() && b->text()==name)key=b;
            }
            if(!key)return false;
            key->click();
            app.processEvents();
        }
        return settle();
    };
    editKeys[0]->click();
    if(!settle() || !typeKeys({"n","0","a","@","e","x","a","m","p","l","e",".","o","r","g"}) ||
       !capture("compose-to") || !typeKeys({"Done"}) || fields[0]->text()!="n0a@example.org")return 119;
    editKeys[1]->click();
    if(!settle() || !typeKeys({"Caps","N","0","X","Y","Z","Done"}) || fields[1]->text()!="N0XYZ")return 120;
    editKeys[2]->click();
    if(!settle() || !typeKeys({"Shift","H","i","Symbols"}) || !capture("compose-symbols") ||
       !typeKeys({"!","Letters","Backspace","Done"}) || fields[2]->text()!="Hi")return 121;
    fields[2]->setSelection(1,1);
    editKeys[2]->click();
    if(!settle() || !typeKeys({"f","Cancel"}) || fields[2]->text()!="Hi")return 122;
    if(!click("Body keys") || !typeKeys({"Shift","H","e","l","l","o",",","Enter","7","3","Space","k"}) ||
       !capture("compose-message") || !typeKeys({"Done"}) || message->toPlainText()!="Hello,\n73 k" ||
       !click("Cancel"))return 123;
    qInfo()<<"Compose QWERTY checks passed for To, Cc, Subject, Message, Shift, Caps, Symbols, Cancel and Enter";
    #include "batch_checks.inc"
    if(app.arguments().contains("--sandbox")){
        auto fits=[&]{
            for(auto b:p.page->findChildren<QPushButton*>())
                if(b->isVisible() && (!p.page->rect().contains(b->geometry()) ||
                   b->fontMetrics().horizontalAdvance(b->text())>b->width()-24))return false;
            return p.rect().contains(p.page->geometry());
        };
        p.maintenanceSample={{"current","v0.1.4-beta"},{"error","Insert a FAT32 drive."}};
        p.setup(Panel::Update);
        if(!settle() || enabledKey("Install Update") || !enabledKey("Check Again"))return 206;
        p.maintenanceSample={{"current","v0.1.4-beta"},{"token",QString(64,'a')},{"shared",true},
                             {"accountReason","FT8 and the MIDI mapper use k4user. The account will be kept."},
                             {"version","v0.1.5-beta"},{"restart",true}};
        if(!click("Check Again") || !capture("usb-update") || !fits() || !click("Install Update") ||
            p.maintenanceChoice!="update")return 207;
        p.maintenanceChoice.clear();
        auto accountBox=[&]{return p.page->findChild<QCheckBox*>("removeK4User");};
        if(!click("Uninstall Winlink") || !capture("usb-uninstall") || !fits() ||
           !accountBox() || !accountBox()->isVisible() || accountBox()->isEnabled() || accountBox()->isChecked() ||
           !click("Yes, Uninstall") || !p.maintenanceChoice.isEmpty() || enabledKey("Remove Fn Row") ||
           !fits() || !click("Remove Winlink") || p.maintenanceChoice!="keep")return 208;
        p.maintenanceSample["shared"]=false;
        p.maintenanceSample["accountReason"]="The MIDI mapper uses k4user. The account will be kept.";
        p.setup(Panel::Uninstall);
        if(!settle() || !accountBox() || accountBox()->isEnabled() || !click("Cancel"))return 210;
        p.maintenanceSample["accountReason"]="";
        p.maintenanceSample["accountToken"]=QString(64,'b');
        for(auto key:QStringList{"Cancel","Keep Fn Row","Remove Fn Row"}){
            p.maintenanceChoice.clear();
            p.setup(Panel::Uninstall);
            if(!settle() || !accountBox() || !accountBox()->isEnabled() || accountBox()->isChecked() ||
               !capture("usb-optional") || !click("Yes, Uninstall") || !capture("usb-last") || !fits() ||
               !click(key) || p.maintenanceChoice!=(key=="Cancel"?"":key=="Keep Fn Row"?"keep":"remove"))return 209;
            p.maintenanceChoice.clear();
            p.setup(Panel::Uninstall);
            if(!settle() || !accountBox() || accountBox()->isChecked())return 211;
            accountBox()->click();
            if(!click("Yes, Uninstall") || !p.maintenanceChoice.isEmpty() || accountBox()->isEnabled() ||
               !accountBox()->isChecked() || !capture("usb-remove-user") || !fits() || !click(key) ||
               p.maintenanceChoice!=(key=="Cancel"?"":key=="Keep Fn Row"?"keep-row-delete-user":"remove-row-delete-user"))return 212;
        }
        p.home();settle();
        qInfo()<<"USB update and both Fn uninstall choices passed";
        const auto before=p.db.state;
        p.script=QDir::current().filePath("k4-pat/transfer.py");
        p.drive=test.path()+"/usb";
        auto writeFile=[&](QString relative,const QByteArray &bytes){
            QFile f(p.drive+"/"+relative);
            return f.open(QIODevice::WriteOnly) && f.write(bytes)==bytes.size();
        };
        auto selectFile=[&](int n){
            auto list=p.page->findChild<QListWidget*>("attachmentList");
            if(!list || !list->item(n))return false;
            list->setCurrentRow(n);return settle();
        };
        QByteArray payload(10000,'X');payload[4]='\0';payload[9]=char(255);
        if(!QDir().mkpath(p.drive+"/Field reports") ||
           !writeFile("Field reports/Check-in.csv",payload) ||
           !writeFile("Field reports/Map.jpg",QByteArray(1048577,'A')) ||
           !writeFile("Field reports/Weather.txt","Clear") ||
           !writeFile("Notes.txt","Notes"))return 180;
        auto draft=mail("Drafts","N0ABC","N0XYZ","Status update","Here is the latest check-in list.");
        draft["cc"]="N0DEF";
        p.compose(draft);
        if(!settle() || !click("Attach") || !headerBack() || !click("Open folder") ||
           !click("Up one level") || !click("Open folder") || !selectFile(1) || enabledKey("Add file") ||
           !selectFile(0) || !capture("usb-picker") || !click("Add file") ||
           !enabledKey("Files (1)") || Panel::airtime(10000)!="2 min 40 s")return 181;
        if(!click("Attach") || !click("Open folder") || !selectFile(2) ||
           !click("Add file") || !capture("usb-compose") || !click("Files (2)") ||
           !selectFile(1) || !click("Remove selected") || !click("Attach") ||
           !click("Open folder") || !writeFile("Field reports/Check-in.csv","Changed") ||
           !click("Add file") || !enabledKey("Refresh") || !click("Back") ||
           !enabledKey("Files (1)") || !click("Save Draft"))return 182;
        auto rows=subset(p.db.request({{"op","open"}})["mail"].toObject()["Messages"].toArray(),"Drafts");
        auto restored=rows.at(0).toObject();
        auto attached=restored["files"].toArray();
        for(auto name:{"to","cc","subject","body","id"})if(str(restored,name)!=str(draft,name))return 183;
        if(attached.size()!=1 || QByteArray::fromBase64(str(attached.at(0).toObject(),"data").toLatin1())!=payload)return 184;
        auto received=mail("Inbox","N0XYZ","N0ABC","Field report","Attached is the check-in list.");
        received["files"]=attached;
        received["read"]=true;
        p.folder="Inbox";p.detail(received);
        if(!settle() || !capture("usb-message") || !click("Save attachment") || !capture("usb-save") ||
           !click("Save to USB") || !click("Done") || !click("Save attachment") ||
           !click("Save to USB") || !click("Done"))return 185;
        for(auto filename:{"Check-in.csv","Check-in (1).csv"}){
            QFile saved(p.drive+"/K4-Pat/Attachments/"+filename);
            if(!saved.open(QIODevice::ReadOnly) || saved.readAll()!=payload)return 186;
        }
        if(!p.db.save(before))return 187;
        p.drive.clear();p.home();settle();
        qInfo()<<"Front USB picker, 1 MiB limit, changed file, draft, individual save, no overwrite and binary readback passed";
    }
    // Reproduce the mode change with two distinct 40 m dials and a rejected first tune.
    auto cross=state;
    cross["mode"]="VARA HF";cross["vara.remote"]="AJ7C";cross["vara.dial"]="7100500";cross["vara.bw"]="2750";
    cross["vara.gateways"]=Rows{Obj{{"call","AJ7C"},{"dial",7100500},{"bw","2750"}}};
    cross["gateways"]=Rows{directory.at(0),Obj{{"call","KO0OOO"},{"dial",7090000},{"bw","500"}}};
    QFile switched(test.path()+"/switch"),refuse(test.path()+"/refuse");
    if(!switched.open(QIODevice::WriteOnly))return 124;
    switched.close();
    if(!p.db.save(cross) || !click("Send / Receive") || !p.isVara() || !click("ARDOP") ||
       !refuse.open(QIODevice::WriteOnly))return 124;
    refuse.close();
    auto tapGateway=[&](int n=1,bool wait=true){
        auto list=p.page->findChild<QListWidget*>();
        if(!list || !list->isEnabled() || list->count()!=2)return false;
        auto pos=list->visualItemRect(list->item(n)).center();
        for(auto type:{QEvent::MouseButtonPress,QEvent::MouseButtonRelease}){
            QMouseEvent e(type,pos,Qt::LeftButton,type==QEvent::MouseButtonPress?Qt::LeftButton:Qt::NoButton,Qt::NoModifier);
            app.sendEvent(list->viewport(),&e);
        }
        return !wait || settle();
    };
    if(!tapGateway() || p.channel("dial")!="7098500" || !click("Review connection") ||
       !enabledKey("Tune VFO A") || !refuse.remove())return 125;
    if(!tapGateway() || p.channel("dial")!="7090000" || p.channel("remote")!="KO0OOO" ||
       !capture("ardop-switch") || !click("Review connection") || !settle() || !click("Cancel"))return 126;
    if(!click("VARA HF") || p.channel("dial")!="7100500" || !click("ARDOP") ||
       !tapGateway() || !tapGateway(0,false) || !p.busy || !tapGateway() ||
       p.channel("remote")!="KO0OOO" || p.channel("dial")!="7090000")return 127;
    auto channels=p.page->findChild<QListWidget*>();
    QKeyEvent up(QEvent::KeyPress,Qt::Key_Up,Qt::NoModifier);
    app.sendEvent(channels,&up);
    if(!settle() || p.channel("remote")!="N0XYZ" || !switched.open(QIODevice::ReadOnly))return 129;
    auto order=switched.readAll();
    qInfo()<<"Selected gateway order"<<order;
    switched.close();
    if(order!="AJ7C\nN0XYZ\nKO0OOO\nKO0OOO\nAJ7C\nKO0OOO\nKO0OOO\nN0XYZ\nKO0OOO\nN0XYZ\n" ||
       !switched.remove())return 130;
    if(!p.db.save(state))return 128;
    p.home();
    qInfo()<<"VARA HF 7100500 to ARDOP 7090000: failure, retap, mode selection, rapid changes and keyboard passed";
    if(!settle() || enabledKey("Setup") || !capture("mailbox") ||
       !openSetup() || !password() || password()->isEnabled() || saved())return 19;
    auto count=[&]{
        auto spin=p.page->findChild<QSpinBox*>("k4SetupMaxAttempts");
        return spin ? spin->value() : -1;
    };
    auto cwId=[&]{return p.page->findChild<QCheckBox*>("k4SetupCwId");};
    if(!click("ARDOP") || count()!=3 || !click("−") || count()!=2 || enabledKey("−") ||
       !click("Cancel") || count()!=3 || !capture("ardop"))return 76;
    if(!cwId() || !cwId()->isChecked() || cwId()->text()!="CW ID")return 98;
    cwId()->click();
    if(!click("Cancel") || !cwId()->isChecked())return 99;
    cwId()->click();
    if(!settle() || !checkBox("cw-id"))return 100;
    for(int i=3;i<15;++i)if(!click("+"))return 77;
    if(count()!=15 || enabledKey("+") || !click("Cancel") || !click("+") || !click("+"))return 78;
    cwId()->click();
    if(cwId()->isChecked() ||
       !click("Save") || count()!=5 || !click("Back") || !openSetup() || !click("ARDOP") ||
       count()!=5 || cwId()->isChecked() ||
       p.db.request({{"op","open"}})["mail"].toObject().value("cwId").toBool(true) ||
       !click("Station Setup"))return 78;
    qInfo()<<"CW ID default, contrast, cancel and saved preference passed";
    auto varaId=[&]{return p.page->findChild<QCheckBox*>("k4SetupVaraCwId");};
    auto standardVara=[&]{
        for(auto b:p.page->findChildren<QPushButton*>()){
            auto title=b->text();
            if(title=="Auto" || title=="Legacy" || title=="2027" || title.startsWith("Waveform") ||
               title=="Import from Front USB" || title=="Use Setup")return false;
        }
        for(auto l:p.page->findChildren<QLabel*>())
            if(l->text().contains("waveform",Qt::CaseInsensitive) || l->text().contains("4.9.1"))return false;
        return true;
    };
    // A radio upgraded with the withdrawn option selected must still connect.
    auto previousVara=p.db.state;
    previousVara["varaWave"]="2027";
    previousVara["varaOverrides"]=Obj{{"N0VHF@14101200","2027"}};
    if(!p.db.save(previousVara))return 197;
    if(!click("VARA HF") || !capture("vara-setup") || !varaId() || !varaId()->isChecked() ||
       p.cwIdEnabled() || !standardVara() || count()!=3 || !click("−") ||
       count()!=2 || enabledKey("−"))return 102;
    for(int i=2;i<15;++i)if(!click("+"))return 198;
    if(count()!=15 || enabledKey("+"))return 198;
    varaId()->click();
    if(!checkBox("vara-cw-id"))return 156;
    varaId()->click();
    if(!click("Cancel") || !varaId()->isChecked() || !standardVara() || count()!=3 || !click("+"))return 157;
    varaId()->click();
    if(!click("Save") || !standardVara() || varaId()->isChecked() ||
       !click("Back") || !openSetup() || !click("VARA HF") || varaId()->isChecked() ||
       !standardVara() || count()!=4 ||
       p.db.request({{"op","open"}})["mail"].toObject().value("vara.connectRequests").toInt()!=4 ||
       !click("ARDOP") || count()!=5 || !click("Station Setup"))return 158;
    qInfo()<<"VARA HF call range, independent ARDOP settings, CW ID, cancel and persistence passed";
    auto remember=p.page->findChild<QCheckBox*>();
    if(!remember)return 20;
    if(!checkBox("setup"))return 43;
    if(!password()->isEnabled())return 21;
    // Both Setup fields use the same inline keyboard, without a Keys popup.
    auto checkPad=[&](QString name){
        auto box=p.page->findChild<QWidget*>("passwordKeyboard");
        auto pad=p.page->findChild<QWidget*>("k4PasswordKeys");
        auto entry=password();
        if(!box || !pad || !pad->isVisible() || !entry || p.page->findChild<QPushButton*>("passwordKeys"))return false;
        auto eye=box->findChild<QPushButton*>("passwordVisibility");
        auto first=pad->findChild<QPushButton*>("k4PasswordKey0");
        auto erase=pad->findChild<QPushButton*>("k4PasswordErase");
        if(!eye || !first || !erase || !erase->autoRepeat() || !first->isVisible())return false;
        int gap=first->mapTo(box,QPoint()).y()-entry->geometry().bottom()-1;
        qInfo()<<name<<"password field"<<entry->geometry()<<"gap"<<gap<<"key"<<first->size();
        if(!headerBack() || !box->rect().contains(pad->geometry()) || !pad->rect().contains(erase->geometry()) ||
           !erase->visibleRegion().contains(erase->rect()) || gap<7 || gap>20 || first->height()<42 || first->width()<50 || entry->height()<52 ||
           eye->height()!=entry->height() || !p.rect().contains(pad->mapTo(&p,pad->rect().bottomRight())))return false;
        auto tap=[&](QString key){
            for(auto b:pad->findChildren<QPushButton*>())
                if(b->isVisible() && b->isEnabled() && b->text()==key){
                    if(b->focusPolicy()!=Qt::NoFocus)return false;
                    b->click();return true;
                }
            return false;
        };
        if(!tap("Caps")||!tap("A")||!tap("Symbols")||!tap("&&")||!tap("+")||!settle()||
           !capture(name+"-symbols")||!tap("Letters")||!tap("Z")||!tap("Caps")||
           !tap("Space")||!tap("q")||entry->text()!="A&+Z q"||!click("Clear")||!entry->text().isEmpty())return false;
        entry->setText("test-only-12");entry->setFocus();
        if(!checkEye(box,entry) || !capture(name+"-masked"))return false;
        eye->click();settle();
        if(!capture(name+"-shown"))return false;
        entry->setCursorPosition(5);
        auto pos=entry->inputMethodQuery(Qt::ImCursorRectangle).toRectF().center();
        entry->end(false);
        QMouseEvent press(QEvent::MouseButtonPress,pos,Qt::LeftButton,Qt::LeftButton,Qt::NoModifier);
        QMouseEvent release(QEvent::MouseButtonRelease,pos,Qt::LeftButton,Qt::NoButton,Qt::NoModifier);
        app.sendEvent(entry,&press);app.sendEvent(entry,&release);
        if(entry->cursorPosition()!=5 || !tap("Backspace") || entry->text()!="testonly-12" ||
           !tap("-") || entry->text()!="test-only-12")return false;
        entry->setSelection(5,4);
        if(!tap("Backspace")||entry->text()!="test--12")return false;
        entry->insert("only");entry->end(false);
        if(!tap("3")||entry->displayText()!="test-only-123")return false;
        eye->click();
        return entry->echoMode()==QLineEdit::Password;
    };
    if(!checkPad("winlink"))return 35;
    if(!click("Save") || !saved())return 22;
    for(auto name:QStringList{"panel/winlink.login","engine/winlink.key","panel/mail.json"}){
        QFile f(test.path()+"/"+name);
        if(!f.open(QIODevice::ReadOnly)||f.readAll().contains("test-only-123"))return 23;
    }
    if(!click("Remote Password")||!password()||!capture("remote"))return 53;
    if(!checkPad("globe"))return 36;
    password()->setText("synthetic-globe");
    if(!checkEye(p.page,password())||!click("Save Password")||!password()->text().isEmpty() ||
       !capture("remote-saved"))return 54;
    auto remoteSaved=[&]{return p.db.request({{"op","remoteStatus"}})["saved"].toBool();};
    if(!remoteSaved() || !click("Forget") || !click("Keep Password") || !remoteSaved())return 55;
    if(!click("Forget") || !click("Forget Password") || remoteSaved() || !saved())return 56;
    password()->setText("synthetic-globe");
    if(!click("Save Password")||!click("Back")||!openMailbox()||!click("Send / Receive")||!click("Review connection"))return 57;
    auto warning=[&]{
        for(auto l:p.page->findChildren<QLabel*>())if(l->text().contains("Tune VFO A to 7098500 Hz."))return true;
        return false;
    };
    for(int n=0;n<15 && !warning();++n)settle();
    if(!warning()||enabledKey("Transmit")||!capture("blocked")||!click("Cancel")||!click("Back"))return 58;
    auto selectedBand=[&](QString name){
        auto key=p.page->findChild<QPushButton*>("calibrateBand"+name);
        return key && key->isChecked() && key->isEnabled() && key->height()>=44;
    };
    if(!openSetup()||!click("TX Audio Calibration")||!waitFor("Calibrate")||
       !settle()||!selectedBand("80m")||!headerBack()||!capture("calibration-80")||
       !click("20m")||!waitFor("Calibrate")||!selectedBand("20m")||
       !click("40m")||!waitFor("Calibrate")||!selectedBand("40m")||!capture("calibration")||
       !click("Practice simulation")||!click("Simulate calibration")||!click("Stop")||
       !click("K4 TEST measurement")||!waitFor("Calibrate"))return 59;
    QFile marker(test.path()+"/stop");
    if(!marker.open(QIODevice::WriteOnly))return 60;
    marker.close();
    for(auto b:p.page->findChildren<QPushButton*>())if(b->text().startsWith("Calibrate"))b->click();
    settle(250);
    if(!p.busy||enabledKey("Back")||enabledKey("20m")||!enabledKey("Stop")||
       !capture("measuring")||!click("Stop")||!settle(3000))return 61;
    if(!marker.remove() || !waitFor("Calibrate") || !click("Calibrate") || !settle(3000) ||
       !waitFor("Recalibrate")||!settle()||!capture("measured"))return 62;
    auto meter=p.page->findChild<QProgressBar*>();
    if(!meter || meter->value()!=7 || !meter->text().contains("Target 6–7"))return 164;
    for(auto b:p.page->findChildren<QPushButton*>())
        if(b->text().startsWith("Recalibrate") && b->width()<b->fontMetrics().horizontalAdvance(b->text())+26)return 63;
    if(!click("Back")||!openMailbox())return 64;
    qInfo()<<"Remote login, blocked dial, TEST controls, Stop and saved calibration passed using fixtures";
    // Abort from the real review controls, using only the synthetic worker.
    auto abortSession=[&](bool early){
        auto mode=p.hfMode(),band=p.channel("gatewayBand"),call=p.channel("remote"),dial=p.channel("dial");
        auto messages=p.db.rows("Messages");
        auto logs=p.db.rows("Logs").size();
        QFile flag(test.path()+"/abort");
        if(p.sessionScript!=fixture.fileName() || !flag.open(QIODevice::WriteOnly))return false;
        flag.write(early?"early":"exchange");flag.close();
        for(auto b:p.page->findChildren<QPushButton*>())
            if(b->text().startsWith("Transmit") && b->isEnabled())b->click();
        if(!p.busy || !waitFor("Abort")){qWarning()<<"Session did not start";return false;}
        for(auto b:p.page->findChildren<QPushButton*>())
            if(b->text()=="Abort"){b->click();b->click();}
        if(!p.busy || enabledKey("Abort") || enabledKey("Review connection") || !settle(5000)){
            qWarning()<<"Abort did not wait for cleanup";return false;
        }
        if(!flag.open(QIODevice::ReadOnly) || flag.readAll()!="finished"){
            qWarning()<<"Missing worker acknowledgment";capture("abort-failed");return false;
        }
        flag.close();
        if(!waitFor("Review connection")){qWarning()<<"Gateways did not reappear";capture("abort-failed");return false;}
        auto list=p.page->findChild<QListWidget*>();
        bool notice=false;
        for(auto l:p.page->findChildren<QLabel*>())if(l->isVisible() && l->text().startsWith("Aborted"))notice=true;
        if(!notice || !list || !list->isVisible() || !list->currentItem() ||
           !list->currentItem()->text().startsWith(call) || !enabledKey("Review connection") ||
           enabledKey("Done") || p.hfMode()!=mode || p.channel("gatewayBand")!=band ||
           p.channel("dial")!=dial || p.db.rows("Messages")!=messages ||
           p.db.rows("Logs").size()!=logs+(early?0:1) || !flag.remove()){
            qWarning()<<"Unexpected Abort state"<<notice<<p.hfMode()<<p.channel("gatewayBand")
                      <<p.channel("dial")<<p.db.rows("Logs").size()<<logs;
            capture("abort-failed");return false;
        }
        if(!early && str(p.db.rows("Logs").first().toObject(),"status")!="Aborted")return false;
        qInfo()<<mode<<"Abort returned to gateways after worker exit, preserved selection and mail, early"<<early;
        return capture(early?"abort-early":p.isVara()?"abort-vara":"abort-ardop") &&
               click("Review connection") && waitFor("Transmit");
    };
    auto showsLimit=[&](int count){
        for(auto l:p.page->findChildren<QLabel*>())
            if(l->isVisible() && l->text().contains(QString("Up to %1 call attempts").arg(count)))return true;
        return false;
    };
    if(!click("Outbox") || !click("Send / Receive") || !click("VARA HF") || !p.isVara() ||
       !p.channel("dial").isEmpty())return 103;
    if(!click("Refresh RMS list") || !waitFor("Refresh RMS list") || !p.isVara() ||
       enabledKey("Done")){output();capture("refresh-failure");return 109;}
    auto vlist=p.page->findChild<QListWidget*>();
    if(!headerKeys() || !vlist || !vlist->isVisible() || vlist->count()!=1 || !vlist->item(0)->text().startsWith("N0VHF") ||
       !capture("vara-refreshed"))return 104;
    checkPopups();
    vlist->itemActivated(vlist->item(0));
    if(!settle() || p.channel("dial")!="14101200" || !capture("vara-gateway") || !standardVara() ||
       !click("Review connection") || !waitFor("Transmit") || !standardVara() || !click("Cancel"))return 105;
    if(!click("ARDOP") || p.channel("remote")!="N0XYZ" ||
       !click("VARA HF") || !standardVara() || !click("Review connection") || !waitFor("Transmit") ||
       !showsLimit(4) || !capture("vara-review") || !abortSession(false) || !standardVara() ||
       p.sessionScript!=fixture.fileName() || !click("Transmit") ||
       !output().contains("VARA HF request passed") || !click("Done") || !click("Inbox") ||
       !click("Send / Receive") || !click("ARDOP"))return 106;
    qInfo()<<"VARA HF setup, gateway and review omit waveform controls. Obsolete 2027 settings ignored. Standard session passed";
    auto stations=p.page->findChild<QListWidget*>();
    QFile tuning(test.path()+"/tuning");
    if(!tuning.open(QIODevice::ReadOnly) || tuning.readAll()!="tune\ntune\ntune\ntune\n")return 131;
    tuning.close();
    if(!tuning.remove())return 132;
    if(!stations||stations->count()!=1||stations->currentRow()!=0||tuning.exists()||
       !click("40 m")||!click("All bands")||stations->count()!=491||tuning.exists())return 68;
    auto bandKey=p.page->findChild<QPushButton*>("gatewayBand");
    auto bar=stations->verticalScrollBar();
    auto surface=stations->viewport();
    auto mouse=[&](QWidget *widget,QEvent::Type action,QPoint pos){
        QMouseEvent event(action,pos,action==QEvent::MouseMove?Qt::NoButton:Qt::LeftButton,
                          action==QEvent::MouseButtonRelease?Qt::NoButton:Qt::LeftButton,Qt::NoModifier);
        app.sendEvent(widget,&event);
    };
    auto drag=[&](QWidget *widget,QPoint begin,QPoint middle,QPoint end){
        mouse(widget,QEvent::MouseButtonPress,begin);
        mouse(widget,QEvent::MouseMove,middle);
        mouse(widget,QEvent::MouseButtonRelease,end);
        settle();
    };
    qInfo()<<"Directory viewport"<<surface->size()<<"bar"<<bar->size()<<"max"<<bar->maximum();
    checkPopups();
    if(!bandKey||!bar->isVisible()||bar->width()!=40||bar->maximum()<20000||
       !capture("gateway-list")||surface->height()<4*GatewayList::RowHeight)return 80;
    drag(surface,{100,160},{100,120},{100,64});
    if(bar->value()!=96 || tuning.exists())return 81;
    drag(surface,{100,120},{100,80},{100,120});
    drag(surface,{100,120},{130,120},{130,120});
    if(bar->value()!=96 || tuning.exists())return 82;
    drag(bar,{24,22},{24,44},{24,62});
    qInfo()<<"Scrollbar position after 40 px drag"<<bar->value();
    if(bar->value()!=216 || tuning.exists())return 83;
    auto track=QPoint(24,bar->height()-12);
    mouse(bar,QEvent::MouseButtonPress,track);
    QEventLoop hold;
    QTimer::singleShot(650,&hold,&QEventLoop::quit);
    hold.exec();
    if(bar->value()!=216)return 89;
    mouse(bar,QEvent::MouseButtonRelease,track);
    settle();
    int offset=bar->value();
    if(offset<=216 || offset>216+surface->height() || tuning.exists())return 84;
    auto entries=p.page->findChildren<QLineEdit*>();
    if(entries.size()!=2)return 169;
    entries[0]->setText("N0TMP");entries[1]->setText("7101234");
    if(!openSetup() || !click("ARDOP") || !click("Back") || !headerKeys() || tuning.exists())return 170;
    stations=p.page->findChild<QListWidget*>();
    entries=p.page->findChildren<QLineEdit*>();
    if(!stations || entries.size()!=2 || entries[0]->text()!="N0TMP" || entries[1]->text()!="7101234" ||
       stations->verticalScrollBar()->value()!=offset || p.channel("remote")=="N0TMP")return 171;
    bandKey=p.page->findChild<QPushButton*>("gatewayBand");
    bar=stations->verticalScrollBar();surface=stations->viewport();
    qInfo()<<"Gateway SETUP round trip kept draft and scroll position without retuning";
    for(int i=0;i<3;++i){
        auto center=bandKey->rect().center();
        mouse(bandKey,QEvent::MouseButtonPress,center);
        if(!stations->isVisible())return 85;
        mouse(bandKey,QEvent::MouseButtonRelease,center);
        settle();
        if(stations->isVisible() || !enabledKey("40 m") || !enabledKey("10 m") || !enabledKey("Cancel"))return 86;
        for(auto key:p.page->findChildren<QPushButton*>()){
            if(key->text()=="Refresh RMS list" || key->text()=="160 m" || key->text()=="Cancel"){
                if(i==0)qInfo()<<key->text()<<key->size();
                if(key->size()!=bandKey->size())return 90;
            }
        }
        if(!click("Cancel") || !stations->isVisible() || bar->value()!=offset || tuning.exists())return 87;
    }
    if(!click("All bands")||!click("20 m")||stations->count()!=490 || bar->value()!=0 ||
       !click("20 m")||!capture("gateway-bands")||!click("Cancel"))return 88;
    // Select a channel well below the fold. Another row lists the same
    // callsign on a different frequency. Leave without opening Review.
    auto chosen=stations->item(325);
    stations->scrollToItem(chosen,QAbstractItemView::PositionAtCenter);
    settle();
    auto point=stations->visualItemRect(chosen).center();
    mouse(surface,QEvent::MouseButtonPress,point);
    mouse(surface,QEvent::MouseButtonRelease,point);
    if(!settle()||!click("Back")||!click("Back"))return 91;
    auto reloaded=p.db.request({{"op","open"}})["mail"].toObject();
    if(str(reloaded,"gatewayBand")!="20 m"||str(reloaded,"remote")!="N0T326"||
       str(reloaded,"dial")!="14130600"||str(reloaded,"bw")!="2000")return 92;
    p.db.state=reloaded;
    if(!openMailbox()||!click("Send / Receive"))return 93;
    stations=p.page->findChild<QListWidget*>();
    if(!stations||stations->count()!=490||stations->currentRow()!=325||
       !stations->viewport()->rect().contains(stations->visualItemRect(stations->currentItem()))||
       !capture("gateway-restored")||!tuning.open(QIODevice::ReadOnly)||tuning.readAll()!="tune\ntune\n")return 94;
    tuning.close();
    if(!click("20 m")||!click("All bands")||!click("Back")||!click("Send / Receive"))return 95;
    stations=p.page->findChild<QListWidget*>();
    if(!stations||stations->count()!=491||stations->currentRow()!=326||
       !tuning.open(QIODevice::ReadOnly)||tuning.readAll()!="tune\ntune\ntune\n")return 96;
    tuning.close();
    if(!tuning.remove())return 97;
    bar=stations->verticalScrollBar();surface=stations->viewport();
    qInfo()<<"Reopening Send / Receive applied the exact saved gateway once on each entry";
    if(!click("All bands")||!click("160 m")||stations->count()!=1||
       stations->item(0)->flags()!=Qt::NoItemFlags||!click("160 m")||!click("40 m")||
       stations->count()!=1||bar->isVisible()||tuning.exists())return 88;
    qInfo()<<"491 gateways: band picker, cancel, filtering, 1:1 list drag, bounded scrollbar and no drag tuning passed";
    stations->setCurrentRow(0);
    settle();
    if(tuning.exists())return 69;
    mouse(surface,QEvent::MouseButtonPress,{100,20});
    mouse(surface,QEvent::MouseButtonRelease,{103,23});
    stations->itemActivated(stations->item(0));
    if(!settle(3000)||!tuning.open(QIODevice::ReadOnly)||tuning.readAll()!="tune\n")return 70;
    bool confirmed=false;
    for(auto l:p.page->findChildren<QLabel*>())if(l->text().contains("Dial confirmed"))confirmed=true;
    if(!confirmed||!capture("tuned"))return 71;
    tuning.close();
    auto refreshed=[&]{
        auto list=p.page->findChild<QListWidget*>();
        return !p.isVara() && enabledKey("Refresh RMS list") && enabledKey("40 m") &&
            list && list->isVisible() && list->count()==2 && list->currentRow()==1 &&
            list->item(0)->text().startsWith("N0NEW") && list->currentItem()->text().startsWith("N0XYZ");
    };
    if(!click("Refresh RMS list") || !waitFor("Refresh RMS list") || !refreshed() ||
       !capture("ardop-refreshed"))return 107;
    if(!click("Refresh RMS list") || !output().contains("Directory unavailable") ||
       !click("Done") || !refreshed() || !tuning.open(QIODevice::ReadOnly) || tuning.readAll()!="tune\n")return 108;
    qInfo()<<"RMS refresh returned directly to both HF lists. Error dismissal kept the band and channel without retuning.";
    if(!click("Review connection")||password()||!waitFor("Transmit"))return 71;
    if(!abortSession(false) || !abortSession(true))return 143;
    if(!showsLimit(5) || !capture("call-review") || p.sessionScript!=fixture.fileName() ||
       !click("Transmit") || !output().contains("Fixture received five-call limit") || !click("Done") ||
       !click("Send / Receive") || !click("Review connection") || !waitFor("Transmit"))return 79;
    qInfo()<<"ARDOP call range, cancel, save, review and synthetic session request passed";
    qInfo()<<"Gateway selection tuned once. Filtering and directory refresh did not tune.";
    bool enabled=false;
    for(auto b:p.page->findChildren<QPushButton*>())if(b->text().startsWith("Transmit")&&b->isEnabled())enabled=true;
    if(!enabled||!click("Use another password")||!password()||!password()->text().isEmpty())return 25;
    if(!checkBox("review"))return 44;
    password()->setText("session-test");
    if(!checkEye(p.page,password()))return 42;
    auto sessionEntry=password();
    if(!click("Keys"))return 72;
    auto editor=p.page->findChild<QWidget*>("passwordKeyboard");
    if(!editor || !checkEye(editor,editor->findChild<QLineEdit*>("winlinkPassword")))return 73;
    auto closeEditor=[&](QString name){
        for(auto b:editor->parentWidget()->findChildren<QPushButton*>())
            if(b->text()==name){b->click();return settle();}
        return false;
    };
    if(!click("3")||!closeEditor("Cancel")||sessionEntry->text()!="session-test"||!click("Keys"))return 74;
    editor=p.page->findChild<QWidget*>("passwordKeyboard");
    if(!editor||!click("Clear")||!click("3")||!closeEditor("Done")||sessionEntry->text()!="3"||
       sessionEntry->echoMode()!=QLineEdit::Password)return 75;
    qInfo()<<"Password eye passed on Setup, keyboard and review including timeout, Done and Cancel";
    if(!click("Cancel")||!click("Back")||!openSetup()||!password()||!password()->text().isEmpty())return 26;
    password()->setText("replacement");
    if(!click("Save")||!saved()||!click("Forget password")||!click("Cancel")||!saved())return 27;
    if(!openSetup()||!click("Forget password")||!click("Save")||saved())return 28;
    if(QFileInfo::exists(test.path()+"/engine/winlink.key")||QFileInfo::exists(test.path()+"/panel/winlink.login"))return 29;
    if(!enabledKey("Station Setup"))return 30;
    p.page->findChild<QCheckBox*>()->click();
    password()->setText("testing");
    if(!click("Save")||!saved())return 31;
    auto original=p.db.state;
    auto empty=original;empty["Messages"]=Rows{};
    if(!p.db.save(empty)||!click("Back")||!openSetup())return 32;
    p.page->findChildren<QLineEdit*>().first()->setText("N0XYZ");
    if(!click("Save")||saved()||QFileInfo::exists(test.path()+"/panel/winlink.login"))return 33;
    if(!p.db.save(original))return 34;
    qInfo()<<"Remember, reuse, override, replace, cancel, forget and callsign change passed";
    if(app.arguments().contains("--sandbox") && app.arguments().contains("--propagation")){
        // The test wrapper runs the real worker and binary with an isolated cache.
        p.propScript=QDir::current().filePath("forecast_test.py");
        auto tunedBefore=QFileInfo(tuning).size();
        auto stored=state;
        stored["mode"]="ARDOP";stored["gatewayBand"]="All bands";
        stored["gateways"]=Rows{
            Obj{{"call","N0XYZ"},{"dial",7098500},{"rf",7100000},{"grid","DM13"},{"bw","500"},{"km",1636},{"bearing",160}},
            Obj{{"call","N0ABC"},{"dial",14101500},{"rf",14103000},{"grid","FN31"},{"bw","2000"},{"km",3940},{"bearing",70}},
            Obj{{"call","N0VHF"},{"dial",21097500},{"rf",21099000},{"grid","EM10"},{"bw","500"},{"km",2700},{"bearing",110}},
            Obj{{"call","N0NEW"},{"dial",7063500},{"bw","500"}}};
        stored["propagation"]=Obj{{"online",false}};
        if(!p.db.save(stored))return 144;
        p.setup(Panel::Propagation);p.show();
        auto idle=[&]{
            for(int n=0;n<200;++n){
                if(!settle(150))continue;
                bool running=false;
                for(auto proc:p.page->findChildren<QProcess*>())
                    if(proc->state()!=QProcess::NotRunning)running=true;
                if(!running)return true;
            }
            return false;
        };
        if(!idle() || !capture("path-setup") || !click("Save") || !idle())return 145;
        checkPopups();
        p.hfPage();
        if(!idle() || !capture("path-list") || p.pathValues.size()!=3){
            qWarning()<<"Missing forecast values"<<p.pathValues.size();return 146;
        }
        auto list=p.page->findChild<QListWidget*>();
        if(!list || !list->currentItem() || list->item(0)->data(PathDelegate::Percent).toInt()>100 ||
            list->item(3)->data(PathDelegate::Percent).toInt()!=255 || !click("Path %") ||
            list->currentItem()->data(Qt::UserRole).toJsonObject()["call"]!="N0XYZ")return 147;
        if(!click("Propagation") || !idle() || !headerBack() || !capture("path-hours"))return 148;
        if(app.arguments().contains("--regional")){
            auto line=p.page->findChild<QLabel*>("regionalForecast");
            auto score=p.page->findChild<QLabel*>("pathScore");
            if(!line || !score || !line->isVisible() || !score->isVisible() ||
               !line->text().contains("Radio forecast") || !score->text().contains("Path score") ||
               line->fontMetrics().horizontalAdvance(line->text())>line->width() ||
               !enabledKey("Keep in Inbox"))return 190;
            auto today=QDateTime::fromSecsSinceEpoch(p.forecastEpoch*3600).toUTC().date().toString(Qt::ISODate);
            auto day=p.pathInfo["regional"].toObject()[today].toObject();
            for(auto value:p.pathValues){
                auto v=value.toArray();
                if(v.size()!=4)return 191;
                int storm=day[v[3].toString()].toObject()["storm"].toInt(-1);
                int rel=v[2].toArray().at(0).toInt();
                if(storm<0 || v[0].toArray().at(0).toInt()!=(rel*(100-storm)+50)/100)return 192;
            }
            qInfo()<<"Regional forecast and path score"<<line->text()<<score->text();
        }
        if(app.arguments().contains("--weather") && (!click("Update via Internet") || !idle() ||
           !capture("path-updated") || !p.pathInfo.contains("wwvAt")))return 149;
        if(!click(p.hourText(3).left(2)+"Z") || !idle() || p.previewHour!=3 ||
           !capture("path-preview") || !click("Propagation") || !idle() || !click("WWV via radio") ||
           !capture("path-request") || !click("Queue in Outbox") || !idle())return 150;
        auto row=p.db.rows("Messages").first().toObject();
        if(str(row,"to")!="INQUIRY@winlink.org" || str(row,"subject")!="REQUEST" || str(row,"body")!="PROP_WWV" ||
           !click("Propagation") || !idle() || !click("WWV via radio") || enabledKey("Queue in Outbox"))return 151;
        QString note;
        if(!p.commitPat(Obj{{"station","N0XYZ"},{"status","Exchange complete"},{"sent",Rows{row["id"]}}},{},note) ||
           !p.bulletinRequests()["PROP_WWV"].toObject()["sent"].toBool())return 152;
        auto reply=mail("Inbox","SERVICE","N0ABC","INQUIRY: PROP_WWV","Synthetic");
        if(!p.commitPat(Obj{{"station","N0XYZ"},{"status","Exchange complete"},{"inbox",Rows{reply}},
            {"bulletins",Obj{{"PROP_WWV",reply["id"]}}}},{},note) || !p.bulletinRequests().isEmpty() ||
            p.db.rows("Messages")!=stored["Messages"].toArray())return 153;
        p.setup(Panel::Propagation);
        if(!idle() || !click("Clear propagation cache") || !click("Confirm clear") || !idle() ||
           !p.pathValues.isEmpty() || p.db.rows("Messages")!=stored["Messages"].toArray())return 154;
        if(QFileInfo(tuning).size()!=tunedBefore)return 155;
        qInfo()<<"Forecast settings, live model, path sort, UTC preview, radio queue, duplicate protection, reply handling, clear and zero tuning passed";
    }
    qInfo()<<"LCD safe area checks"<<layoutChecks<<"passed"<<bezelOk;
    if(!bezelOk)return 215;
    if(app.arguments().contains("--sandbox"))return 0;
    // Normal production-worker checks must never tune the physical receiver.
    auto noGateway=p.db.state;
    noGateway["gateways"]=Rows{};noGateway["vara.gateways"]=Rows{};
    if(!p.db.save(noGateway))return 142;
    p.sessionScript=productionScript;
    p.home();
    if(!settle() || !click("Send / Receive"))return 7;
    if(!click("Check Outbox") || !output().contains("Pat validated"))return 8;
    if(!app.arguments().contains("--no-rx") &&
        (!click("Done") || !click("Send / Receive") || !click("Check RX") || !output().contains("receiver ready")))return 9;
    if(!click("Done") || !click("Send / Receive") || !click("Review connection"))return 10;
    if(!p.page->findChild<QLineEdit*>() || p.page->findChild<QLineEdit*>()->echoMode()!=QLineEdit::Password)return 11;
    // Let the read-only VFO check finish before the test destroys its page.
    auto poller=p.page->findChild<QProcess*>();
    if(!poller || (poller->state()!=QProcess::NotRunning && !poller->waitForFinished(5000)))return 101;
    if(!click("Cancel"))return 12;
    QString summary;
    auto received=mail("Inbox","N0XYZ","N0ABC","Return","Incoming test");
    Obj reply{{"sent",Rows{sample.value("id")}},{"inbox",Rows{received}},{"status","Recovered"},{"station","N0XYZ"}};
    if(!p.commitPat(reply,{},summary) || subset(p.db.rows("Messages"),"Sent").size()!=1 || subset(p.db.rows("Messages"),"Inbox").size()!=1)return 13;
    qInfo()<<"Offscreen K4 Pat panel checks passed";
    return 0;
}

enum Section { Station, Remote, Calibration, Ardop, Vara, Propagation, Signature, Update, Uninstall, Simulation };
void openSetup(Obj gateway={},QString message={}){
    if(busy)return;
    gatewayReturn=gateway;
    setup(Station,message);
    if(live)prepareData({},[](Obj){});
}
void leaveSetup(){
    if(busy)return;
    auto previous=gatewayReturn;
    gatewayReturn={};
    if(previous.isEmpty())home();
    else hfPage({},false,previous);
}
void setup(Section section=Station, QString message={}) {
    if(busy)return;
    if(!live){start("Station setup");stationSetup();return;}
    newPage(true);
    body->setSpacing(12);
    auto top=line(body);
    auto back=headerKey(top,false,[this]{leaveSetup();});
    label(top,"Winlink Setup","setupTitle",1);
    label(top,section==Simulation?"PRACTICE":section==Calibration?"K4 TEST":
          section==Vara?"XaraNext":section==Ardop?"PAT   •   ARDOP":"PAT   •   "+hfMode(),"note");
    auto layout=line(body);layout->setSpacing(18);body->setStretch(1,1);
    auto nav=new QVBoxLayout;
    layout->addLayout(nav);nav->setSpacing(6);
    const QStringList names{"Station Setup","Remote Password","TX Audio Calibration","ARDOP","VARA HF","Propagation","Signature","Update from Front USB","Uninstall Winlink"};
    int selected=section==Simulation?Calibration:section;
    QList<QPushButton*> navigation{back};
    for(int n=0;n<names.size();++n){
        auto tab=button(nav,names[n],[=]{
            if(selected!=n)setup(Section(n));
        },"setupTab");
        tab->setFixedSize(246,48);
        tab->setCheckable(true);tab->setChecked(selected==n);
        if(n==selected)connect(tab,&QPushButton::clicked,page,[=]{tab->setChecked(true);});
        navigation<<tab;
    }
    nav->addStretch();
    body=new QVBoxLayout;
    layout->addLayout(body,1);body->setSpacing(12);
    // FT8 starts the Station page at the identity fields. Repeating the
    // selected tab title here would clip the last keyboard row on the LCD.
    if(section==Station){stationSetup(message);page->show();return;}
    auto title=line(body);
    label(title,section==Remote?"K4 remote password":names[selected],"title",1);
    if(section==Update || section==Uninstall){
        maintenance(section==Uninstall,navigation);
        page->show();return;
    }
    if(section==Remote)remoteSetup(title,message);
    if(section==Ardop)ardopSetup(message);
    if(section==Vara)varaSetup(message);
    if(section==Propagation)propSetup(message);
    if(section==Signature){
        auto enabled=new PanelCheckBox("Add my signature to new messages, replies and forwards");
        enabled->setChecked(db.state.value("signMail").toBool());
        body->addWidget(enabled);
        auto text=new QPlainTextEdit(str(db.state,"signature"));
        text->setPlaceholderText("Enter a signature");
        body->addWidget(text,1);
        auto note=label(body,message,"gold");note->setWordWrap(true);
        auto row=line(body);
        button(row,"Keys",[=]{composeKeyboard("Signature",nullptr,text);});
        row->addStretch();
        button(row,"Cancel",[this]{leaveSetup();});
        button(row,"Save",[=]{
            auto sig=text->toPlainText().trimmed();
            if(enabled->isChecked() && sig.isEmpty()){note->setText("Enter your signature or clear the checkbox.");return;}
            auto next=db.state;
            next["signature"]=sig;
            next["signMail"]=enabled->isChecked();
            if(save(next))setup(Signature,"Signature saved.");
        },"primary");
    }
    if(selected==Calibration)calibrationSetup(navigation,section==Simulation);
    page->show();
}

bool varaCwIdEnabled() const {
    return db.state.value("vara.cwId").toBool(true);
}

void varaSetup(QString message) {
    auto cwId=new PanelCheckBox("CW ID");
    cwId->setObjectName("k4SetupVaraCwId");
    cwId->setChecked(varaCwIdEnabled());
    body->addWidget(cwId);
    label(body,"Send your callsign in Morse at 20 WPM when the session ends.","dim")->setWordWrap(true);
    auto status=label(body,message,"note");
    status->setWordWrap(true);
    connect(cwId,&QCheckBox::toggled,page,[=]{
        status->setText(cwId->isChecked()!=varaCwIdEnabled()?"Tap Save to keep your changes.":message);
    });
    body->addStretch();
    auto actions=line(body);
    button(actions,"Save",[=]{
        Obj next=db.state;
        next["vara.cwId"]=cwId->isChecked();
        if(db.save(next))setup(Vara,"VARA HF settings saved.");
        else status->setText("Unable to save VARA HF settings.");
    },"primary");
    button(actions,"Cancel",[this]{setup(Vara);});
    actions->addStretch();
}

int callLimit() const {
    int limit=db.state.value("connectRequests").toInt(3);
    return limit>=2 && limit<=15 ? limit : 3;
}

bool cwIdEnabled() const {
    return db.state.value("cwId").toBool(true);
}

void ardopSetup(QString message) {
    // Same attempt control and save/cancel behavior as FT8 TX sequencing.
    auto attempts=line(body);
    label(attempts,"Maximum call attempts");
    auto count=new QSpinBox;
    auto minus=button(attempts,"−",[count]{count->stepDown();});
    count->setObjectName("k4SetupMaxAttempts");
    count->setRange(2,15);
    count->setValue(callLimit());
    count->setButtonSymbols(QAbstractSpinBox::NoButtons);
    count->setFixedSize(64,48);
    count->setAlignment(Qt::AlignCenter);
    count->setStyleSheet("background:#18222d;color:#edf3f9;border:1px solid #526a7e;border-radius:5px;font:bold 20px sans-serif;");
    attempts->addWidget(count);
    auto plus=button(attempts,"+",[count]{count->stepUp();});
    minus->setFixedSize(64,48);plus->setFixedSize(64,48);
    attempts->addStretch();
    label(body,"Choose 2 to 15 calls, including the first. Winlink stops calling when it decodes the reply. The default is 3.","dim")->setWordWrap(true);
    body->addSpacing(6);
    auto cwId=new PanelCheckBox("CW ID");
    cwId->setObjectName("k4SetupCwId");
    cwId->setChecked(cwIdEnabled());
    body->addWidget(cwId);
    label(body,"Send your callsign in Morse after each digital ID, including at the end of the session.","dim")->setWordWrap(true);
    auto status=label(body,message,"note");
    auto update=[=]{
        int value=count->value();
        minus->setEnabled(value>count->minimum());
        plus->setEnabled(value<count->maximum());
        bool changed=value!=callLimit() || cwId->isChecked()!=cwIdEnabled();
        status->setText(changed?"Tap Save to keep your changes.":message);
    };
    connect(count,qOverload<int>(&QSpinBox::valueChanged),page,update);
    connect(cwId,&QCheckBox::toggled,page,update);
    update();
    body->addStretch();
    auto actions=line(body);
    button(actions,"Save",[=]{
        Obj next=db.state;
        next["connectRequests"]=count->value();
        next["cwId"]=cwId->isChecked();
        if(db.save(next))setup(Ardop,"ARDOP settings saved.");
        else status->setText("Unable to save ARDOP settings.");
    },"primary");
    button(actions,"Cancel",[this]{setup(Ardop);});
    actions->addStretch();
}

void remoteSetup(QHBoxLayout *top,QString message) {
    body->setSpacing(7);
    auto result=db.request({{"op","remoteStatus"}});
    bool available=result["ok"].toBool(),saved=result["saved"].toBool();
    label(top,!available?"Unavailable":saved?"Saved":"Not saved",saved?"note":"gold");
    label(body,"Use your Globe password. Winlink saves its own login across reboots.","dim")->setWordWrap(true);
    auto controls=passwordEditor(body,saved?"Enter a replacement":"Enter the K4 Globe password");
    auto entry=controls.entry;
    auto status=label(body,!available?"Cannot read the saved login. Replace it or try again.":
        !message.isEmpty()?message:"Save changes before switching sections.",message.isEmpty()?"gold":"note");
    status->setWordWrap(true);
    status->setMinimumHeight(48);
    body->addStretch();
    auto buttons=line(body);
    auto store=button(buttons,saved?"Replace Password":"Save Password",[=]{
        if(entry->text().isEmpty())return;
        auto bytes=entry->text().toUtf8();
        auto digest=QCryptographicHash::hash(bytes,QCryptographicHash::Sha384).toHex();
        bytes.fill(0);entry->setText(QString());
        bool ok=db.request({{"op","remoteSave"},{"digest",QString::fromLatin1(digest)}})["ok"].toBool();
        digest.fill(0);
        if(ok)setup(Remote,"Login saved. Use Check RX in Send / Receive to verify the password.");
        else status->setText("Cannot save this login. Check local storage.");
    },"primary");
    auto check=[=]{store->setEnabled(!entry->text().isEmpty());};
    connect(entry,&QLineEdit::textChanged,page,check);check();
    connect(entry,&QLineEdit::returnPressed,store,&QPushButton::click);
    if(!available)button(buttons,"Retry",[this]{setup(Remote);});
    auto confirm=button(buttons,"Forget Password",[=]{
        if(db.request({{"op","remoteForget"}})["ok"].toBool())setup(Remote,"K4 remote login removed from Winlink.");
        else status->setText("Unable to remove this login. Check local storage.");
    },"danger");
    confirm->hide();
    buttons->addStretch();
    auto keep=button(buttons,"Keep Password",[this]{setup(Remote);});
    keep->hide();
    auto forget=button(buttons,"Forget",[=]{},"danger");
    forget->setVisible(saved || !available);
    connect(forget,&QPushButton::clicked,page,[=]{
        entry->setText(QString());
        controls.box->setEnabled(false);
        store->hide();forget->hide();confirm->show();keep->show();keep->setFocus();
        status->setText("Forget Winlink’s K4 remote login? The Globe password will stay unchanged.");
    });
}

static QString vfoText(const Obj &v){
    if(!v.contains("dial"))return "VFO A unavailable";
    return QString("VFO A   %1 MHz    /    %2").arg(v["dial"].toInt()/1e6,0,'f',6)
        .arg(str(v,"band").isEmpty()?"Out of band":str(v,"band"));
}

// One guarded mode change on entry or an explicit calibration-band selection.
// This worker has no gateway, modem or transmit request.
void prepareData(Obj req,std::function<void(Obj)> done){
    if(busy)return;
    auto owner=page;
    busy=true;owner->setEnabled(false);
    auto proc=new QProcess(owner);
    auto finish=[=]{
        auto reply=QJsonDocument::fromJson(proc->readAllStandardOutput()).object();
        proc->deleteLater();
        busy=false;
        if(page!=owner)return;
        owner->setEnabled(true);
        if(reply.isEmpty())reply["error"]="Cannot confirm DATA A. Check the radio.";
        done(reply);
    };
    connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),owner,finish);
    connect(proc,&QProcess::errorOccurred,owner,[=](QProcess::ProcessError e){
        if(e==QProcess::FailedToStart)finish();
    });
    req["action"]="prepareData";
    startWorker(proc,"/usr/bin/python3",{"-E","-s","-B",sessionScript});
    proc->write(QJsonDocument(req).toJson(QJsonDocument::Compact)+"\n");
    proc->closeWriteChannel();
}

// Status has no access to PTT. All radio operations, including these snapshots,
// run in a separate k4user worker so an unavailable radio cannot freeze the UI.
Action watchRadio(int target,std::function<void(Obj)> update,bool immediate=true) {
    auto owner=page;
    auto timer=new QTimer(owner);
    timer->setInterval(1500);
    auto proc=new QProcess(owner);
    auto poll=[=]{
        if(busy || page!=owner || proc->state()!=QProcess::NotRunning)return;
        proc->setProperty("change",owner->property("radioChange"));
        startWorker(proc,"/usr/bin/python3",{"-E","-s","-B",sessionScript});
        Obj request{{"action","radioStatus"},{"dial",target}};
        proc->write(QJsonDocument(request).toJson(QJsonDocument::Compact)+"\n");
        proc->closeWriteChannel();
    };
    auto finish=[=]{
        auto line=QJsonDocument::fromJson(proc->readAllStandardOutput()).object();
        if(page!=owner || busy || proc->property("change")!=owner->property("radioChange"))return;
        auto v=line["result"].toObject();
        if(v.isEmpty())v["reason"]="Cannot check the K4. Waiting for radio status.";
        update(v);
    };
    connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),owner,finish);
    connect(proc,&QProcess::errorOccurred,owner,[=](QProcess::ProcessError e){
        if(e==QProcess::FailedToStart)finish();
    });
    connect(timer,&QTimer::timeout,owner,poll);
    timer->start();if(immediate)poll();
    return poll;
}

void calibrationSetup(QList<QPushButton*> nav,bool simulate){
    body->setSpacing(8);
    auto modes=line(body);
    auto real=button(modes,"K4 TEST measurement",[=]{if(simulate)setup(Calibration);},simulate?"":"selected");
    auto practice=button(modes,"Practice simulation",[=]{if(!simulate)setup(Simulation);},simulate?"selected":"");
    modes->addStretch();nav<<real<<practice;
    auto freq=label(body,"Checking VFO A…","note");
    QList<QPushButton*> bands;
    if(!simulate){
        auto grid=new QGridLayout;
        grid->setSpacing(7);body->addLayout(grid);
        const QStringList names{"160m","80m","60m","40m","30m","20m","17m","15m","12m","10m","6m"};
        for(int i=0;i<names.size();++i){
            auto key=new QPushButton(names[i]);
            key->setObjectName("calibrateBand"+names[i]);
            key->setCheckable(true);
            key->setProperty("role","setupTab");
            key->setStyleSheet("QPushButton{text-align:center;}");
            key->setFixedHeight(48);
            grid->addWidget(key,i/6,i%6);
            bands<<key;nav<<key;
        }
    }
    auto measured=label(body,"Reading Winlink calibration…","dim");
    measured->setWordWrap(true);
    label(body,simulate?"Practice moves the meter without connecting to the radio. The K4 stays in receive.":
        "The K4 keys in TEST to measure TX audio. An external amplifier relay may switch. Winlink saves the measured level for this band and audio setup.")->setWordWrap(true);
    auto meter=new QProgressBar;
    meter->setRange(0,10);meter->setValue(0);meter->setFormat("Measured ALC  %v    •    Target 6–7");
    meter->setMinimumHeight(38);meter->setAlignment(Qt::AlignCenter);
    meter->setStyleSheet("QProgressBar{color:white;background:#101e2a;border:1px solid #526a7e;font:bold 17px sans-serif;}QProgressBar::chunk{background:#297864;}");
    body->addWidget(meter);
    auto problems=label(body,"","gold");problems->setWordWrap(true);
    auto progress=label(body,"","note");progress->setWordWrap(true);
    body->addStretch();
    auto actions=line(body);
    auto startTest=button(actions,"Calibrate in K4 TEST",[]{},"primary");
    // Keep the longer Recalibrate label and the adjacent Stop target stable.
    startTest->setMinimumWidth(252);
    auto stop=button(actions,"Stop",[]{},"danger");
    actions->addStretch();
    startTest->setEnabled(false);stop->setEnabled(false);
    if(simulate){
        freq->setText("Practice only");
        measured->setText("Simulated readings never qualify a band for transmission.");
        startTest->setText("Simulate calibration");startTest->setEnabled(true);
        meter->setFormat("Simulated ALC  %v    •    Target 6–7");
        auto animation=new QTimer(page);
        auto end=[=](QString text){
            animation->stop();progress->setText(text);
            startTest->setEnabled(true);stop->setEnabled(false);
        };
        connect(startTest,&QPushButton::clicked,page,[=]{
            startTest->setEnabled(false);stop->setEnabled(true);
            meter->setValue(0);progress->setText("Simulating ALC…");animation->start(600);
        });
        connect(animation,&QTimer::timeout,page,[=]{
            meter->setValue(meter->value()+1);
            if(meter->value()>=6)end("Practice complete. No settings changed.");
        });
        connect(stop,&QPushButton::clicked,page,[=]{end("Practice stopped.");});
        return;
    }
    auto refresh=watchRadio(0,[=](Obj v){
        int dial=v["dial"].toInt();
        if(freq->property("dial").toInt()!=dial){
            if(freq->property("dial").toInt()>0)progress->clear();
            meter->setValue(0);
        }
        freq->setProperty("dial",dial);
        freq->setText(vfoText(v)+(v["dataA"].toBool()?"    •    DATA A":""));
        for(auto key:bands){
            key->setChecked(key->text()==str(v,"band"));
            key->setEnabled(dial>0);
        }
        measured->setText(str(v,"detail"));
        problems->setText(str(v,"reason"));
        startTest->setText(str(v,"calibration")=="measured"?"Recalibrate in K4 TEST":"Calibrate in K4 TEST");
        startTest->setEnabled(v["ready"].toBool() && dial>0);
    },false);
    auto prepare=[=](QString band){
        if(busy)return;
        Obj request;
        if(!band.isEmpty()){
            request["band"]=band;
            request["expected"]=freq->property("dial").toInt();
        }
        page->setProperty("radioChange",page->property("radioChange").toInt()+1);
        startTest->setEnabled(false);
        meter->setValue(0);measured->clear();problems->clear();
        freq->setText(band.isEmpty()?"Checking DATA A on the current band…":"Selecting "+band+" and DATA A…");
        prepareData(request,[=](Obj reply){
            auto result=reply["result"].toObject();
            freq->setProperty("dial",result["dial"].toInt());
            progress->setText(str(reply,"error"));
            refresh();
        });
    };
    for(auto key:bands)connect(key,&QPushButton::clicked,page,[=]{prepare(key->text());});
    prepare({});
    auto proc=new QProcess(page);
    auto heartbeat=new QTimer(page);
    connect(heartbeat,&QTimer::timeout,page,[=]{proc->write("ping\n");});
    connect(startTest,&QPushButton::clicked,page,[=]{
        if(busy || !startTest->isEnabled())return;
        busy=true;
        for(auto b:nav)b->setEnabled(false);
        startTest->setEnabled(false);stop->setEnabled(true);
        meter->setValue(0);progress->setText("Starting K4 TEST measurement…");
        proc->setProperty("answer",false);
        Obj req{{"action","calibrate"},{"dial",freq->property("dial").toInt()},{"confirm","K4 TEST"}};
        startWorker(proc,"/usr/bin/python3",{"-E","-s","-B",sessionScript});
        proc->write(QJsonDocument(req).toJson(QJsonDocument::Compact)+"\n");
        heartbeat->start(500);
    });
    connect(stop,&QPushButton::clicked,page,[=]{
        heartbeat->stop();stop->setEnabled(false);proc->write("stop\n");
        progress->setText("Stopping and checking receive…");
    });
    auto read=[=]{
        while(proc->canReadLine()){
            auto out=QJsonDocument::fromJson(proc->readLine()).object();
            if(out.contains("progress"))progress->setText(str(out,"progress"));
            if(out.contains("alc"))meter->setValue(out["alc"].toInt());
            if(out.contains("result") || out.contains("error")){
                proc->setProperty("answer",true);
                auto result=out["result"].toObject();
                if(result.contains("alc"))meter->setValue(result["alc"].toInt());
                progress->setText(out.contains("error")?str(out,"error"):str(result,"status"));
            }
        }
    };
    auto finish=[=]{
        heartbeat->stop();read();busy=false;stop->setEnabled(false);
        for(auto b:nav)b->setEnabled(true);
        if(!proc->property("answer").toBool())
            progress->setText("Measurement interrupted. Check K4 receive and TEST status.");
        refresh();
    };
    connect(proc,&QProcess::readyReadStandardOutput,page,read);
    connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),page,finish);
    connect(proc,&QProcess::errorOccurred,page,[=](QProcess::ProcessError e){
        if(e==QProcess::FailedToStart)finish();
    });
}

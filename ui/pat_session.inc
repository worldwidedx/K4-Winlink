// Panel's native Pat pages. The desktop practice path never enters a radio session.
bool isVara() const { return str(db.state,"mode")=="VARA HF"; }
QString hfMode() const {return isVara()?"VARA HF":"ARDOP";}
// Keep the original ARDOP keys for existing installations.
QString channelKey(QString key) const {return isVara()?"vara."+key:key;}
QString channel(QString key) const {return str(db.state,channelKey(key));}
QString channelWidth() const {
    auto width=channel("bw");
    return width.isEmpty()?(isVara()?"2300":"500"):width;
}
void hfPage(QString notice={},bool tuneRestored=false,Obj previous={}) {
    if(str(db.state,"call").isEmpty() || str(db.state,"grid").isEmpty()){
        openSetup({},"Save your callsign and grid before sending or receiving mail.");
        return;
    }
    auto settings=start("Send / Receive",[this]{home();},true);
    // Keep four 48px gateway rows visible with the full-size header keys.
    body->setSpacing(4);
    auto top=line(body);
    for(const QString &mode:QStringList{"ARDOP","VARA HF"}){
        auto key=button(top,mode,[=]{
            if(mode==hfMode() || busy)return;
            Obj next=db.state;next["mode"]=mode;
            if(save(next))hfPage({},true);
        },mode==hfMode()?"selected":"");
        key->setFixedWidth(105);
    }
    button(top,"Telnet",[this]{reviewPat(true,true);});
    auto gatewayTitle=label(top,"HF gateways","gold",1);
    auto forecastTitle=[=]{
        if(!forecasts())return;
        QString hour=hourText(previewHour).left(2)+"Z";
        gatewayTitle->setText("HF gateways   •   "+hour);
        if(auto sort=page->findChild<QPushButton*>("sortPath"))
            sort->setText(previewHour?("Path "+hour):"Path %");
    };
    forecastTitle();
    button(top,"Propagation",[this]{propPage();});
    // Swap the list for band keys on release. A native Qt popup
    // can receive the release that opened it as another selection.
    const QStringList bands{"All bands","160 m","80 m","60 m","40 m","30 m","20 m","17 m","15 m","12 m","10 m"};
    auto onBand=[](int hz,int n){
        static constexpr int lower[]={0,1800,3500,5200,7000,10100,14000,18068,21000,24890,28000};
        static constexpr int upper[]={30000,2000,4000,5500,7300,10150,14350,18168,21450,24990,29700};
        return hz>=lower[n]*1000 && hz<=upper[n]*1000;
    };
    auto matches=[this](const Obj &gateway){
        return str(gateway,"call")==channel("remote") && gateway["dial"].toInt()==channel("dial").toInt();
    };
    int initialBand=bands.indexOf(channel("gatewayBand"));
    if(initialBand<0){
        // Older installs saved only the channel reviewed for connection.
        initialBand=0;
        for(auto v:db.rows(channelKey("gateways"))){
            if(!matches(v.toObject()))continue;
            for(int n=1;n<bands.size();++n)
                if(onBand(v.toObject()["dial"].toInt(),n)){initialBand=n;break;}
            break;
        }
    }
    auto directory=new QStackedWidget;
    auto gateways=new GatewayList;
    gateways->setStyleSheet("QListWidget{padding:5px 7px;}");
    gateways->setItemDelegate(new PathDelegate(gateways));
    auto picker=new QWidget;
    directory->addWidget(gateways);
    directory->addWidget(picker);
    auto band=button(top,bands[initialBand]+"   ▾",[=]{directory->setCurrentWidget(picker);});
    band->setObjectName("gatewayBand");
    band->setProperty("bandIndex",initialBand);
    auto download=button(top,"Refresh RMS list",[this]{runPat("stations");});
    download->ensurePolished();
    const int keyWidth=download->sizeHint().width();
    band->setFixedWidth(keyWidth);
    body->addWidget(directory,1);
    auto remote=editRow("Remote",previous.value("remote").toString(channel("remote")),"Gateway or peer callsign");
    auto dial=editRow("Dial Hz",previous.value("dial").toString(channel("dial")),"VFO A dial frequency in Hz");
    auto controls=line(body);label(controls,"Bandwidth","dim");
    auto bw=choice(controls,isVara()?QStringList{"500","2300","2750"}:QStringList{"200","500","1000","2000"},previous.value("bw").toString(channelWidth()));
    // Preserve unsaved entries without persisting them or issuing another tune.
    dial->setProperty("tunePending",previous["pending"].toBool());
    connect(settings,&QPushButton::clicked,page,[=]{
        openSetup({{"remote",remote->text()},{"dial",dial->text()},{"bw",bw->currentText()},
                   {"pending",dial->property("tunePending").toBool()},{"scroll",gateways->verticalScrollBar()->value()}});
    });
    label(controls,isVara()?"Hz    •    Tap a gateway to tune VFO A. Use DATA A.":
                           "Hz max    •    Tap a gateway to tune VFO A. Use DATA A.","dim");
    auto status=label(body,notice.isEmpty()?
        "Drag to scroll. Tap a gateway to tune, or enter a dial and tap Tune VFO A.":notice,"gold");
    status->setWordWrap(true);
    auto clearStatus=[=]{
        dial->setProperty("tunePending",false);
        status->setStyleSheet("color:#ffca69;");
        status->setText("Tap Tune VFO A to apply your entry.");
    };
    connect(remote,&QLineEdit::textChanged,page,clearStatus);
    connect(dial,&QLineEdit::textChanged,page,clearStatus);
    auto saveChannel=[=]{
        Obj next=db.state;
        next[channelKey("gatewayBand")]=bands[band->property("bandIndex").toInt()];
        next[channelKey("remote")]=remote->text().trimmed().toUpper();
        next[channelKey("dial")]=dial->text().trimmed();
        next[channelKey("bw")]=bw->currentText();
        return next==db.state || save(next);
    };
    // Keep the list responsive while CAT settles. Serialize requests and
    // never let an earlier reply confirm or save a newer selection.
    auto proc=new QProcess(page);
    auto lockControls=[=](bool lock){
        for(auto w:page->findChildren<QWidget*>(QString(),Qt::FindDirectChildrenOnly)){
            if(w==directory || (!qobject_cast<QAbstractButton*>(w) &&
               !qobject_cast<QLineEdit*>(w) && !qobject_cast<QComboBox*>(w)))continue;
            if(lock && w->isEnabled()){
                w->setProperty("tuneLocked",true);
                w->setEnabled(false);
            }else if(!lock && w->property("tuneLocked").toBool()){
                w->setProperty("tuneLocked",false);
                w->setEnabled(true);
            }
        }
    };
    auto sendTune=[=]{
        auto request=proc->property("requested").toJsonObject();
        proc->setProperty("active",request);
        startWorker(proc,"/usr/bin/python3",{"-E","-s","-B",sessionScript});
        proc->write(QJsonDocument(request).toJson(QJsonDocument::Compact)+"\n");
        proc->closeWriteChannel();
    };
    auto finishTune=[=]{
        auto reply=QJsonDocument::fromJson(proc->readAllStandardOutput()).object();
        auto active=proc->property("active").toJsonObject();
        if(active!=proc->property("requested").toJsonObject()){
            QTimer::singleShot(0,proc,sendTune);
            return;
        }
        auto result=reply["result"].toObject();
        busy=false;
        lockControls(false);
        if(result["held"].toBool() && active["sameBand"].toBool()){
            dial->setProperty("tunePending",false);
            status->setText(vfoText(result)+"    •    Tap the gateway to change bands.");
            return;
        }
        if(proc->exitStatus()==QProcess::NormalExit && proc->exitCode()==0 &&
           !reply.contains("error") && result["dial"].toInt()==active["dial"].toInt()){
            if(!saveChannel())return;
            dial->setProperty("tunePending",false);
            status->setStyleSheet("color:#8de8bd;");
            status->setText(str(active,"target")+"    •    "+vfoText(result)+"    •    Dial confirmed");
        }else{
            auto error=str(reply,"error");
            status->setText(error.isEmpty()?"Dial not confirmed. Tap the gateway to try again.":error);
        }
    };
    connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),page,finishTune);
    connect(proc,&QProcess::errorOccurred,page,[=](QProcess::ProcessError e){
        if(e==QProcess::FailedToStart)finishTune();
    });
    auto tune=[=](bool restored=false){
        auto target=remote->text().trimmed().toUpper();
        int hz=dial->text().trimmed().toInt();
        if(target.isEmpty() || hz<1800000 || hz>=30000000){
            clearStatus();status->setText("Enter a gateway callsign and an HF dial in Hz.");return;
        }
        Obj request{{"action","tune"},{"mode",hfMode()},{"target",target},{"dial",hz},{"bandwidth",bw->currentText()+(isVara()?"":"MAX")},
                    {"call",str(db.state,"call")},{"grid",str(db.state,"grid")}};
        if(restored)request["sameBand"]=true;
        proc->setProperty("requested",request);
        dial->setProperty("tunePending",true);
        status->setStyleSheet("color:#ffca69;");
        status->setText(restored?"Checking the saved gateway against VFO A…":
            QString("Tuning VFO A to %1 Hz for %2…").arg(hz).arg(target));
        lockControls(true);
        if(busy)return;
        busy=true;
        sendTune();
    };
    button(controls,"Tune VFO A",tune);
    auto colorRow=[=](QListWidgetItem *row){
        if(!forecasts())return;
        QString k=pathKey(row->data(Qt::UserRole).toJsonObject());
        auto value=percent(k,previewHour);
        row->setData(PathDelegate::Percent,value);
        row->setData(PathDelegate::Lamp,QColor(lamp(value)));
        auto pred=pathValues.value(k).toArray();
        row->setData(PathDelegate::Risk,previewHour==0 && pred.size()>=2 && pred.at(1).toBool() &&
                     QDateTime::currentSecsSinceEpoch()-epoch(pathInfo,"drapAt")<900);
    };
    auto favoriteKey=[](Obj o){
        return str(o,"call").trimmed().toUpper()+"@"+QString::number(o["dial"].toInt())+"/"+str(o,"bw");
    };
    auto refresh=[=](int n){
        gateways->clear();
        const bool only=gateways->property("favoritesOnly").toBool();
        const auto favorites=db.rows(channelKey("favoriteChannels"));
        QListWidgetItem *saved=nullptr;
        QList<Obj> ordered;
        for(auto v:db.rows(channelKey("gateways")))ordered.append(v.toObject());
        if(byPath && forecasts()){
            auto rank=[=](const Obj &o){auto v=percent(pathKey(o),previewHour);return v>100?-1:v;};
            std::stable_sort(ordered.begin(),ordered.end(),[=](const Obj &a,const Obj &b){return rank(a)>rank(b);});
        }
        for(auto o:ordered){
            int hz=o["dial"].toInt();
            if(!onBand(hz,n))continue;
            bool marked=favorites.contains(favoriteKey(o));
            if(only && !marked)continue;
            QString text=QString("%1     /     %2 kHz     /     %3 Hz     /     %4 km    %5°")
                .arg(str(o,"call")).arg(hz/1000.,0,'f',3).arg(str(o,"bw")).arg(o["km"].toInt()).arg(o["bearing"].toInt());
            auto item=new QListWidgetItem((marked?"★ ":"")+text,gateways);
            item->setData(Qt::UserRole,o);item->setSizeHint(QSize(0,GatewayList::RowHeight));
            colorRow(item);
            if(matches(o) && (!saved || str(o,"bw")==channel("bw")))saved=item;
        }
        if(!gateways->count()){
            auto hint=new QListWidgetItem(only?"No favorites here. Show all and star a gateway on this band.":n?"No gateways on this band. Choose another band or enter a station below.":
                "Enter a station below or refresh the RMS list with Internet access.",gateways);
            hint->setFlags(Qt::NoItemFlags);
        }
        if(saved){
            // Highlight the exact channel without activating it or tuning.
            gateways->setCurrentItem(saved);
            QTimer::singleShot(0,gateways,[gateways]{
                if(auto current=gateways->currentItem())
                    gateways->scrollToItem(current,QAbstractItemView::PositionAtCenter);
            });
        }else gateways->scrollToTop();
    };
    auto grid=new QGridLayout(picker);
    grid->setContentsMargins(0,0,0,0);grid->setSpacing(8);
    grid->setAlignment(Qt::AlignCenter);
    auto filters=new QButtonGroup(picker);
    picker->setStyleSheet("QPushButton:checked{background:#22536c;border-color:#79dccc;color:white;}");
    auto dismiss=[=]{directory->setCurrentWidget(gateways);band->setFocus();};
    for(int n=0;n<=bands.size();++n){
        bool cancel=n==bands.size();
        auto key=new QPushButton(cancel?"Cancel":bands[n]);
        key->setFixedWidth(keyWidth);
        grid->addWidget(key,n/4,n%4);
        if(cancel){
            connect(key,&QPushButton::clicked,page,dismiss);
            continue;
        }
        key->setCheckable(true);
        filters->addButton(key,n);
        if(n==initialBand)key->setChecked(true);
        connect(key,&QPushButton::clicked,page,[=]{
            if(channel("gatewayBand")!=bands[n]){
                Obj next=db.state;
                next[channelKey("gatewayBand")]=bands[n];
                if(!save(next))return;
            }
            if(band->property("bandIndex").toInt()!=n){
                stopForecast();
                band->setProperty("bandIndex",n);
                band->setText(bands[n]+"   ▾");
                refresh(n);
            }
            dismiss();
        });
    }
    auto select=[=](QListWidgetItem *item){
        auto o=item->data(Qt::UserRole).toJsonObject();
        if(o.isEmpty())return;
        remote->setText(str(o,"call"));dial->setText(QString::number(o["dial"].toInt()));bw->setCurrentText(str(o,"bw"));
        tune();
    };
    connect(gateways,&QListWidget::itemClicked,page,select);
    connect(gateways,&QListWidget::itemActivated,page,select);
    refresh(initialBand);
    if(previous.contains("scroll"))QTimer::singleShot(0,gateways,[=]{
        gateways->verticalScrollBar()->setValue(previous["scroll"].toInt());
    });
    auto runForecast=[=]{
        if(!forecasts() || propScript.isEmpty() || busy || forecaster)return;
        Rows keys,all;
        QSet<QString> seen;
        auto add=[&](QListWidgetItem *item){
            if(!item)return;
            auto k=pathKey(item->data(Qt::UserRole).toJsonObject());
            if(!k.isEmpty() && !seen.contains(k)){keys.append(k);seen.insert(k);}
        };
        add(gateways->currentItem());
        // Populate the visible rows first, including a restored selection well down the list.
        int first=gateways->indexAt(QPoint(2,2)).row();
        for(int n=0;first>=0 && n<=gateways->viewport()->height()/GatewayList::RowHeight+1;++n)
            add(gateways->item(first+n));
        for(int i=0;i<gateways->count();++i)add(gateways->item(i));
        for(auto name:{"gateways","vara.gateways"})for(auto v:db.rows(name)){
            auto k=pathKey(v.toObject());if(!k.isEmpty())all.append(k);
        }
        if(keys.isEmpty()){
            if(!gateways->item(0)->data(Qt::UserRole).toJsonObject().isEmpty() &&
               notice.isEmpty() && !dial->property("tunePending").toBool())
                status->setText("Refresh RMS list to add gateway locations for path estimates.");
            return;
        }
        auto owner=page;
        propTask(page,"paths",Obj{{"keys",keys},{"universe",all},{"online",preferences().value("online").toBool(true)}},
            [=](Obj reply){
                if(page!=owner)return;
                if(reply.contains("info"))forecastTitle();
                auto batch=reply["paths"].toObject();
                for(auto it=batch.begin();it!=batch.end();++it)pathValues[it.key()]=it.value();
                if(!batch.isEmpty() || reply.contains("info")){
                    for(int i=0;i<gateways->count();++i){
                        auto row=gateways->item(i);
                        if(batch.isEmpty() || batch.contains(pathKey(row->data(Qt::UserRole).toJsonObject())))colorRow(row);
                    }
                }
                if(reply.contains("error") && !busy && !dial->property("tunePending").toBool())status->setText(str(reply,"error"));
            });
    };
    connect(filters,qOverload<QAbstractButton*>(&QButtonGroup::buttonClicked),page,[=]{QTimer::singleShot(0,page,runForecast);});
    QTimer::singleShot(0,page,runForecast);
    auto forecastTimer=new QTimer(page);
    connect(forecastTimer,&QTimer::timeout,page,runForecast);forecastTimer->start(60000);
    auto r=line(body);
    auto star=button(r,"Star",{});
    auto selectedChannel=[=]{
        auto item=gateways->currentItem();
        return item?item->data(Qt::UserRole).toJsonObject():Obj{};
    };
    auto starState=[=]{
        const auto row=selectedChannel();
        star->setEnabled(!row.isEmpty() && !star->property("tuneLocked").toBool());
        star->setText(db.rows(channelKey("favoriteChannels")).contains(favoriteKey(row))?"Unstar":"Star");
    };
    connect(gateways,&QListWidget::currentItemChanged,page,starState);
    connect(star,&QPushButton::clicked,page,[=]{
        if(busy || selectedChannel().isEmpty())return;
        auto next=db.state;
        auto key=channelKey("favoriteChannels");
        auto marks=db.rows(key);
        auto id=favoriteKey(selectedChannel());
        int pos=0;
        while(pos<marks.size() && marks.at(pos)!=id)++pos;
        if(pos==marks.size())marks.append(id);else marks.removeAt(pos);
        next[key]=marks;
        if(!save(next))return;
        refresh(band->property("bandIndex").toInt());
        starState();
        runForecast();
    });
    starState();
    auto favorites=button(r,"Favorites",{});
    connect(favorites,&QPushButton::clicked,page,[=]{
        bool only=!gateways->property("favoritesOnly").toBool();
        gateways->setProperty("favoritesOnly",only);
        favorites->setText(only?"Show all":"Favorites");
        refresh(band->property("bandIndex").toInt());
        starState();
        runForecast();
    });
    button(r,"Check RX",[this]{runPat("probe");});
    button(r,"Check Outbox",[this]{runPat("validate");});
    button(r,"Recover",[this]{runPat("recover");});
    if(forecasts()){
        auto sort=button(r,previewHour?("Path "+hourText(previewHour).left(2)+"Z"):"Path %",[=]{
            byPath=true;refresh(band->property("bandIndex").toInt());
        },byPath?"selected":"");
        sort->setObjectName("sortPath");
        connect(sort,&QPushButton::clicked,page,[sort]{
            sort->setProperty("role","selected");sort->style()->unpolish(sort);sort->style()->polish(sort);
        });
    }
    r->addStretch();
    button(r,"Review connection",[=]{
        QString call=remote->text().trimmed().toUpper(),freq=dial->text().trimmed();
        if(!QRegularExpression("^(?=[A-Z0-9]*[0-9])(?=[A-Z0-9]*[A-Z])[A-Z0-9]{3,7}(-[0-9]{1,2})?$").match(call).hasMatch()
            || freq.toInt()<1800000 || freq.toInt()>=30000000){
            status->setText("Enter a valid remote callsign and an HF dial in Hz.");return;
        }
        if(dial->property("tunePending").toBool()){
            status->setText("Dial not confirmed. Tap the gateway or Tune VFO A to try again.");
            return;
        }
        if(saveChannel())reviewPat();
    },"primary");
    // Restores can tune only within the current band. Crossing a band boundary
    // requires a gateway selection or an explicit Tune VFO A tap.
    if(tuneRestored && gateways->currentItem() &&
       matches(gateways->currentItem()->data(Qt::UserRole).toJsonObject())){
        connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),page,[=]{QTimer::singleShot(0,page,runForecast);});
        tune(true);
    }
}

void reviewPat(bool useSaved=true,bool net=false,bool mailbox=false){
    if(busy)return;
    if(net && str(db.state,"call").isEmpty()){openSetup({},"Save your callsign before connecting.");return;}
    Action back=[=]{if(mailbox)home();else hfPage();};
    if(net){
        start("Telnet",back,false,"Internet");
        label(body,"Winlink CMS    /    cms.winlink.org    /    TCP 8772","title");
    }else{
        start("Review "+hfMode()+" transmission");
        label(body,QString("%1    /    %2 Hz    /    %3 Hz%4").arg(channel("remote"),channel("dial"),channelWidth(),isVara()?"":" max"),"title");
    }
    auto queued=subset(db.rows("Messages"),"Outbox");
    label(body,net?QString("%1 queued   •   Send and receive over the Internet   •   No RF").arg(queued.size()):
        isVara()?QString("%1 queued   •   Up to %2 call attempts   •   CW ID   %3").arg(queued.size()).arg(callLimit(true)).arg(varaCwIdEnabled()?"20 WPM":"Off"):
        QString("%1 queued   •   Up to %2 call attempts   •   Send and receive mail").arg(queued.size()).arg(callLimit(false)),"gold");
    auto list=new QListWidget;body->addWidget(list,1);
    for(auto v:queued){
        auto o=v.toObject();list->addItem(str(o,"to")+"    /    "+str(o,"subject"));
    }
    if(queued.isEmpty())list->addItem(net?"Pickup only. Your Outbox is empty.":"Pickup only. Connecting still transmits RF.");
    QString call=str(db.state,"call");
    auto login=db.request({{"op","status"},{"call",call}});
    bool saved=useSaved && login["saved"].toBool();
    QLineEdit *pass=nullptr;
    QCheckBox *remember=nullptr;
    if(saved){
        auto auth=line(body);
        label(auth,"Using saved Winlink password for "+call,"dim",1);
        button(auth,"Use another password",[=]{reviewPat(false,net,mailbox);});
    }else{
        pass=passwordRow("Existing Winlink account");
        remember=new PanelCheckBox("Remember Winlink Password");
        body->addWidget(remember);
    }
    auto problem=label(body,login["ok"].toBool()?"":"Saved login unavailable. Enter a password or check Setup.","gold");
    problem->setVisible(!problem->text().isEmpty());
    label(body,net?"Review all queued messages before connecting.":"Verify frequency, bandwidth, power and clear channel. Use an existing account.","gold");
    auto check=label(body,net?"Telnet uses your K4 network connection. Message traffic is unencrypted.":"Checking VFO A and TX calibration…","dim");
    check->setWordWrap(true);
    auto r=line(body);
    button(r,"Cancel",back)->setFocus();
    if(net){
        button(r,"Check Outbox",[this]{runPat("validate",{},false,true);});
        button(r,"Recover",[this]{runPat("recover",{},false,true);});
    }
    r->addStretch();
    auto go=button(r,net?"Connect via Internet":"Transmit && connect",[=]{
        if(saved){runPat("connect","",true,net);return;}
        if(pass->text().isEmpty())return;
        QString secret=pass->text();pass->clear();
        if(remember->isChecked()&&!db.request({{"op","remember"},{"call",call},{"password",secret}})["ok"].toBool()){
            problem->setText("Password could not be saved. Check Setup or uncheck Remember and try again.");
            problem->show();return;
        }
        runPat("connect",secret,false,net);
    },net?"primary":"danger");
    check->setProperty("ready",net);
    auto update=[=]{
        go->setEnabled(check->property("ready").toBool() && (saved || !pass->text().isEmpty()));
    };
    if(pass)connect(pass,&QLineEdit::textChanged,page,update);
    update();
    if(net)return;
    watchRadio(channel("dial").toInt(),[=](Obj v){
        bool ok=v["ready"].toBool();
        check->setProperty("ready",ok);
        check->setText(vfoText(v)+(ok?"    •    TX calibration matches": "    •    "+str(v,"reason")));
        check->setStyleSheet(ok?"color:#8de8bd;":"color:#ffca69;");
        update();
    });
}

bool commitPat(Obj reply,QStringList trace,QString &summary){
    auto next=db.state;
    auto sent=reply["sent"].toArray();
    auto open=bulletinRequests();
    auto accepted=reply["bulletins"].toObject();
    Rows incoming;
    for(auto v:reply["inbox"].toArray()){
        bool bulletin=false;
        for(auto code:accepted.keys())if(open.contains(code) && accepted[code]==v.toObject()["id"])bulletin=true;
        if(!bulletin)incoming.append(v);
    }
    auto inbox=db.preview("Messages",incoming);
    Rows merged=inbox.fresh;
    for(auto v:db.rows("Messages")){
        auto o=v.toObject();
        if(str(o,"folder")=="Outbox" && sent.contains(o["id"])){
            bool service=false;
            for(auto code:open.keys()){
                auto entry=open[code].toObject();
                if(entry["id"]!=o["id"])continue;
                entry["sent"]=true;entry["time"]=double(QDateTime::currentSecsSinceEpoch());
                open[code]=entry;service=true;
            }
            if(service)continue;
            o["folder"]="Sent";
        }
        merged.append(o);
    }
    summary=str(reply,"status")+QString("   /   %1 sent   /   %2 received").arg(sent.size()).arg(inbox.fresh.size());
    for(auto code:accepted.keys()){
        open.remove(code);summary+="   /   "+code+" updated";
    }
    if(!accepted.isEmpty()){pathValues={};pathInfo={};}
    next["bulletins"]=open;
    if(inbox.conflicts){summary="Conflicting message ID. Spool retained for recovery.";return false;}
    auto logs=db.rows("Logs");
    trace<<summary;
    logs.prepend(logEntry(str(reply,"station"),reply.value("mode").toString("ARDOP"),str(reply,"status"),trace.join("\n")));
    next["Logs"]=logs;next["Messages"]=merged;
    if(!db.save(next)){summary="Save failed. Use Recover before connecting again.";return false;}
    return true;
}

void runPat(QString action,QString secret="",bool useSaved=false,bool net=false){
    if(!live||busy)return;
    Obj req{{"call",str(db.state,"call")},{"grid",str(db.state,"grid")},{"action",action},
            {"mode",hfMode()},{"bandwidth",channelWidth()+(isVara()?"":"MAX")}};
    if(net){
        req["mode"]="Telnet";
        req.remove("bandwidth");
    }else if(isVara()){
        // VARA HF 4.9.3 uses the standard tables. Ignore any old station overrides.
        req["wave"]="Legacy";
        if(action=="connect" || action=="probe")req["cwId"]=varaCwIdEnabled();
    }
    if(action=="validate"||action=="connect")req["rows"]=subset(db.rows("Messages"),"Outbox");
    if(action=="recover"||action=="connect")req["bulletins"]=bulletinRequests();
    if(action=="connect"){
        req["target"]=net?"CMS":channel("remote");
        if(!net){
            req["dial"]=channel("dial").toInt();
            req["connectRequests"]=callLimit(isVara());
            if(!isVara())req["cwId"]=cwIdEnabled();
        }
        req["confirm"]=net?"INTERNET":"SEND";
        if(useSaved)req["useSaved"]=true;
        else req["password"]=secret;
    }
    busy=true;
    start(action=="connect"?(net?QString("Telnet"):hfMode())+" session":"Pat   /   "+action,{},false,net?"Telnet":"");
    auto output=new QPlainTextEdit;output->setReadOnly(true);body->addWidget(output,1);
    auto proc=new QProcess(page);
    auto heartbeat=new QTimer(page);
    auto bar=line(body);
    auto stop=button(bar,"Abort",[]{},"danger");
    connect(stop,&QPushButton::clicked,page,[=]{
        stop->setEnabled(false);
        if(action=="connect")proc->setProperty("abortRequested",true);
        heartbeat->stop();proc->write("stop\n");output->appendPlainText("Stopping…");
    });
    auto done=button(bar,"Done",[this,action]{
        if(action=="stations")hfPage();
        else home();
    },"primary");done->hide();
    auto finish=[=]{
        heartbeat->stop();busy=false;
        // The worker must finish mailbox cleanup and release the session lock
        // before another gateway can be selected. Returning here never retunes.
        auto notice=proc->property("gatewayNotice").toString();
        if(proc->property("abortRequested").toBool() &&
           (notice.isEmpty() || proc->exitStatus()!=QProcess::NormalExit || proc->exitCode()!=0))
            notice="Pat stopped unexpectedly. Check K4 receive and use Recover.";
        if(!notice.isEmpty()){if(net)home(notice);else hfPage(notice);return;}
        stop->hide();done->show();
        if(!proc->property("answer").toBool())
            output->appendPlainText("Pat stopped without a result. Check RX and use Recover.");
    };
    auto read=[=]{
        while(proc->canReadLine()){
            auto line=QJsonDocument::fromJson(proc->readLine()).object();
            if(line.contains("progress")){output->appendPlainText(utc()+"    "+str(line,"progress"));continue;}
            if(!line.contains("error") && !line.contains("result"))continue;
            stop->setEnabled(false);
            proc->setProperty("answer",true);
            QString summary=str(line,"error");
            auto result=line["result"].toObject();
            if(result["commit"].toBool()){
                if(commitPat(result,output->toPlainText().split('\n'),summary))proc->write("commit\n");
                else proc->write("keep\n");
            } else if(summary.isEmpty()){
                if(action=="stations"){
                    auto rows=result["stations"].toArray();
                    Obj next=db.state;next[channelKey("gateways")]=rows;
                    if(rows.isEmpty())summary="No gateways returned. The saved list is unchanged.";
                    else if(!db.save(next))summary="Cannot save gateways";
                    else {
                        summary=QString("%1 RMS list updated. %2 %3 across all bands.")
                            .arg(hfMode()).arg(rows.size()).arg(rows.size()==1?"channel":"channels");
                        proc->setProperty("gatewayNotice",summary);
                    }
                }else if(action=="probe")summary="Pat and K4 receiver ready. No RF transmitted.";
                else if(action=="validate")summary="Pat validated the Outbox. No RF transmitted.";
                else summary=str(result,"status");
            }
            if(proc->property("abortRequested").toBool())proc->setProperty("gatewayNotice",summary);
            output->appendPlainText(summary);
        }
    };
    connect(proc,&QProcess::readyReadStandardOutput,page,read);
    connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),page,[=]{read();finish();});
    connect(proc,&QProcess::errorOccurred,page,[=](QProcess::ProcessError e){if(e==QProcess::FailedToStart)finish();});
    connect(heartbeat,&QTimer::timeout,page,[=]{if(proc->state()==QProcess::Running)proc->write("ping\n");});
    startWorker(proc,"/usr/bin/python3",{"-E","-s","-B",sessionScript});
    proc->write(QJsonDocument(req).toJson(QJsonDocument::Compact)+"\n");
    heartbeat->start(1000);
}

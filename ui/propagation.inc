// Independent of CAT and Pat session actions. All work runs under k4user.
QString propScript;
Obj pathInfo, pathValues;
int previewHour=0;
bool byPath=false;
QPointer<QProcess> forecaster;
qint64 forecastEpoch=0;

void stopForecast(){
    if(!forecaster)return;
    auto proc=forecaster.data();
    forecaster.clear();
    proc->disconnect(page);
    proc->kill();
    proc->deleteLater();
}

Obj preferences() const {return db.state.value("propagation").toObject();}
bool forecasts() const {return preferences().value("enabled").toBool(true);}
static QString pathKey(const Obj &channel) {
    auto grid=str(channel,"grid").toUpper();
    int rf=channel["rf"].toInt();
    return grid.isEmpty() || !rf?QString():grid+"/"+QString::number(rf);
}
QString lamp(int v) const {
    auto p=preferences();
    return v<0 || v>100?"#9dabb7":v>=p.value("green").toInt(75)?"#6ee3a9":
           v>=p.value("yellow").toInt(40)?"#ffda57":"#ff8186";
}
int percent(QString key,int hour) const {
    auto data=pathValues.value(key).toArray();
    if(data.isEmpty())return 255;
    auto values=data.first().toArray();
    return hour>=0 && hour<values.size()?values[hour].toInt(255):255;
}
static QString zulu(qint64 stamp){
    return stamp?QDateTime::fromSecsSinceEpoch(stamp).toUTC().toString("dd MMM HH:mm")+"Z":"—";
}
static qint64 epoch(const Obj &data,QString key){return qint64(data.value(key).toDouble());}
QString hourText(int offset) const {
    auto anchor=forecastEpoch?QDateTime::fromSecsSinceEpoch(forecastEpoch*3600).toUTC():QDateTime::currentDateTimeUtc();
    return anchor.addSecs(offset*3600).toString("HH:00")+" UTC";
}
QString weatherLine() const {
    auto t=QDateTime::currentSecsSinceEpoch();
    auto kp=epoch(pathInfo,"wwvAt");
    QStringList s;
    if(pathInfo.contains("sfi") && t-epoch(pathInfo,"fluxAt")<21600)
        s<<"SFI "+QString::number(pathInfo["sfi"].toInt());
    if(kp && t-kp<21600){
        s<<"A "+QString::number(pathInfo["a"].toInt())<<"Kp "+QString::number(pathInfo["kp"].toDouble());
        if(pathInfo["kp"].toDouble()>=5)s<<"Geomagnetic storm";
    }else s<<(kp?"WWV stale":"No current WWV");
    return s.join("   ");
}
void propTask(QObject *owner,QString action,Obj extra,std::function<void(Obj)> receive){
    if(propScript.isEmpty())return;
    auto proc=new QProcess(owner);
    if(action=="paths")forecaster=proc;
    auto read=[=]{
        while(proc->canReadLine()){
            auto obj=QJsonDocument::fromJson(proc->readLine()).object();
            if(obj.contains("info")){
                auto info=obj["info"].toObject();
                auto hour=epoch(info,"at")/3600;
                if(hour!=forecastEpoch || info["ssn"]!=pathInfo["ssn"] ||
                   info.value("regional")!=pathInfo.value("regional")){
                    if(previewHour && hour!=forecastEpoch){
                        const auto remaining=forecastEpoch+previewHour-hour;
                        previewHour=remaining>0 && remaining<24?int(remaining):0;
                    }
                    forecastEpoch=hour;pathValues={};
                }
                pathInfo=info;
            }
            receive(obj);
        }
    };
    connect(proc,&QProcess::readyReadStandardOutput,owner,read);
    connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),owner,[=]{
        read();proc->deleteLater();
        if(proc->exitCode()!=0 || proc->exitStatus()!=QProcess::NormalExit)
            receive(Obj{{"error","Forecast interrupted"}});
    });
    connect(proc,&QProcess::errorOccurred,owner,[=](QProcess::ProcessError e){
        if(e==QProcess::FailedToStart){proc->deleteLater();receive(Obj{{"error","Forecast worker unavailable"}});}
    });
    Obj request=preferences();
    request["action"]=action;
    request["grid"]=db.state.value("grid");
    for(auto it=extra.begin();it!=extra.end();++it)request[it.key()]=it.value();
    startWorker(proc,"/usr/bin/python3",{"-E","-s","-B",propScript});
    proc->write(QJsonDocument(request).toJson(QJsonDocument::Compact)+"\n");
    proc->closeWriteChannel();
}
void propSetup(QString message){
    auto p=preferences();
    auto opts=line(body);
    auto enabled=new PanelCheckBox("Path estimates");enabled->setChecked(forecasts());opts->addWidget(enabled);
    auto online=new PanelCheckBox("Auto internet updates");
    online->setChecked(p.value("online").toBool(true));opts->addWidget(online);
    auto step=[&](QHBoxLayout *r,QString name,int a,int b,int value,int inc){
        label(r,name);
        auto spin=new QSpinBox;
        spin->setRange(a,b);spin->setValue(value);spin->setSingleStep(inc);
        spin->setButtonSymbols(QAbstractSpinBox::NoButtons);
        spin->setFixedSize(64,46);spin->setAlignment(Qt::AlignCenter);
        spin->setStyleSheet("background:#18222d;color:#edf3f9;border:1px solid #526a7e;font:bold 18px sans-serif;");
        button(r,"−",[spin]{spin->stepDown();})->setFixedWidth(53);
        r->addWidget(spin);
        button(r,"+",[spin]{spin->stepUp();})->setFixedWidth(53);
        return spin;
    };
    auto power=line(body);
    auto watts=step(power,"Power (W)",1,1500,p.value("watts").toInt(50),5);
    label(power,"Antenna");
    auto ant=choice(power,{"Dipole","Isotropic"},p["isotropic"].toBool()?"Isotropic":"Dipole");
    auto n=line(body);
    label(n,"Noise");
    auto noise=choice(n,{"High","Residential","Quiet"});
    noise->setCurrentIndex(p.value("noise").toInt(1));
    label(n,"Grid   "+str(db.state,"grid")+"    •    Reference SNR 20 dB-Hz","dim");
    auto colors=line(body);
    auto green=step(colors,"Green %",1,100,p.value("green").toInt(75),5);
    colors->addStretch();
    auto yellow=step(colors,"Yellow %",0,99,p.value("yellow").toInt(40),5);
    auto meter=line(body);
    auto size=label(meter,"Cache used   …","dim",1);
    auto clear=button(meter,"Clear propagation cache",[]{});
    auto status=label(body,message,"gold");status->setWordWrap(true);
    auto usage=[=](Obj reply){
        if(reply.contains("info"))size->setText(QString("Cache used   %1 KiB of 4096").arg((pathInfo["bytes"].toInt()+1023)/1024));
        if(reply.contains("error"))status->setText(str(reply,"error"));
    };
    propTask(page,"info",{},usage);
    connect(clear,&QPushButton::clicked,page,[=]{
        if(!clear->property("confirm").toBool()){
            clear->setProperty("confirm",true);clear->setText("Confirm clear");
            status->setText("Remove forecasts and cached bulletins? Mail and settings stay intact.");
            return;
        }
        clear->setEnabled(false);
        propTask(page,"clear",{},[=](Obj r){
            usage(r);
            if(r["done"].toBool()){
                pathValues={};pathInfo={};status->setText("Propagation cache cleared.");
            }
        });
    });
    body->addStretch();
    auto r=line(body);
    button(r,"Save",[=]{
        if(green->value()<=yellow->value()){status->setText("Green must be above yellow.");return;}
        auto next=db.state;
        next["propagation"]=Obj{{"enabled",enabled->isChecked()},{"online",online->isChecked()},
            {"watts",watts->value()},{"isotropic",ant->currentIndex()==1},{"noise",noise->currentIndex()},
            {"green",green->value()},{"yellow",yellow->value()}};
        if(save(next)){pathValues={};setup(Propagation,"Propagation settings saved.");}
    },"primary");
    button(r,"Cancel",[this]{setup(Propagation);});r->addStretch();
}
Obj bulletinRequests() const {
    auto pending=db.state.value("bulletins").toObject();
    Obj valid;
    for(auto code:pending.keys()){
        auto entry=pending[code].toObject();
        if(entry.value("call")!=db.state.value("call"))continue;
        if(entry["sent"].toBool()){
            // Allow a new request after a lost or unrecognized reply.
            if(QDateTime::currentSecsSinceEpoch()-epoch(entry,"time")<86400)valid[code]=entry;
            continue;
        }
        for(auto value:db.rows("Messages")){
            auto row=value.toObject();
            if(row["id"]==entry["id"] && str(row,"folder")=="Outbox" && str(row,"body")==code &&
               str(row,"subject")=="REQUEST" && str(row,"to")=="INQUIRY@winlink.org" &&
               str(row,"cc").isEmpty() && row["files"].toArray().isEmpty())valid[code]=entry;
        }
    }
    return valid;
}
void propRequest(QString code) {
    start("Propagation request");
    label(body,"To    INQUIRY@winlink.org","title");
    label(body,"Subject    REQUEST","gold");
    label(body,"Message    "+code);
    label(body,"Send with your next normal Winlink session. Reconnect later to collect the reply.","dim")->setWordWrap(true);
    auto pending=bulletinRequests();
    auto status=label(body,pending.contains(code)?"Request already queued or awaiting a reply.":"","gold");
    body->addStretch();
    auto r=line(body);
    button(r,"Cancel",[this]{propPage();});r->addStretch();
    button(r,"Queue in Outbox",[=]{
        auto open=bulletinRequests();
        if(open.contains(code))return;
        auto call=str(db.state,"call");
        auto row=mail("Outbox",call,"INQUIRY@winlink.org","REQUEST",code);
        auto messages=db.rows("Messages");
        for(auto old:messages){
            auto o=old.toObject();
            if(str(o,"folder")=="Outbox" && str(o,"body").trimmed()==code &&
               str(o,"subject")=="REQUEST" && str(o,"to").toUpper().section('@',0,0)=="INQUIRY"){
                status->setText("This request is already in your Outbox.");return;
            }
        }
        messages.prepend(row);
        open[code]=Obj{{"id",row["id"]},{"call",call},{"sent",false}};
        auto next=db.state;next["Messages"]=messages;next["bulletins"]=open;
        if(save(next))hfPage(code+" queued. Use Review connection to send your Outbox.");
    },"primary")->setEnabled(!pending.contains(code));
}
void propPage(){
    start("Propagation",[this]{hfPage();});
    auto local=preferences();
    auto head=line(body);
    label(head,channel("remote")+"   /   "+channel("dial")+" Hz","title",1);
    label(head,QString("Grid %1    •    %2 W    •    20 dB-Hz").arg(str(db.state,"grid"))
          .arg(local.value("watts").toInt(50)),"dim");
    auto summary=label(body,"Checking forecast…","gold");
    auto hours=new QGridLayout;hours->setSpacing(5);body->addLayout(hours);
    auto weather=label(body,"","note");
    auto sources=label(body,"","dim");
    auto outlook=label(body,"","dim");
    auto regional=label(body,"","note");
    regional->setObjectName("regionalForecast");
    auto score=label(body,"","gold");
    score->setObjectName("pathScore");
    auto state=label(body,"","gold");
    state->hide();
    state->setWordWrap(true);
    auto key=QString();
    for(auto v:db.rows(channelKey("gateways"))){
        auto g=v.toObject();
        if(str(g,"call")==channel("remote") && g["dial"].toInt()==channel("dial").toInt()){
            key=pathKey(g);break;
        }
    }
    QList<QPushButton*> cells;
    for(int n=0;n<24;++n){
        auto b=new QPushButton;hours->addWidget(b,n/8,n%8);
        b->setFixedHeight(49);
        connect(b,&QPushButton::clicked,page,[=]{previewHour=n;hfPage();});
        cells.append(b);
    }
    auto actions=line(body);
    auto update=button(actions,"Update via Internet",[]{});
    button(actions,"WWV via radio",[this]{propRequest("PROP_WWV");});
    button(actions,"3-day via radio",[this]{propRequest("PROP_3DAY");});
    auto keep=button(actions,"Keep in Inbox",[]{});
    auto bottom=line(body);
    button(bottom,"Now",[this]{previewHour=0;hfPage();});
    bottom->addStretch();
    label(bottom,"Sort by","dim");
    button(bottom,"Distance",[this]{byPath=false;hfPage();},byPath?"":"selected");
    button(bottom,"Path %",[this]{byPath=true;hfPage();},byPath?"selected":"");
    auto display=[=]{
        int best=-1;
        for(int n=0;n<24;n++){
            int v=percent(key,n);
            if(v<=100 && (best<0 || v>percent(key,best)))best=n;
            auto b=cells[n];
            b->setText(QString("%1Z   %2").arg(hourText(n).left(2),v>100?"—":QString::number(v)+"%"));
            b->setStyleSheet(QString("QPushButton{padding:0;color:%1;border:%2;}").arg(lamp(v),n==previewHour?"2px solid #68d6ff":"1px solid #435466"));
        }
        auto pred=pathValues.value(key).toArray();
        bool risk=pred.size()>=2 && pred.at(1).toBool() && QDateTime::currentSecsSinceEpoch()-epoch(pathInfo,"drapAt")<900;
        summary->setText(!forecasts()?"Enable path estimates in Winlink SETUP.":key.isEmpty()?
            "Select a listed channel with a grid. Refresh RMS list to update locations.":
            best<0?"Path unavailable. Check grid, UTC and solar data.":
            QString("Best   %1   %2%     •     Tap an hour to preview the list    /    %3")
                .arg(hourText(best)).arg(percent(key,best)).arg(risk?"ABS   Absorption risk now":"ABS = absorption risk"));
        auto w=pathInfo;
        auto target=QDateTime::fromSecsSinceEpoch((forecastEpoch+previewHour)*3600).toUTC();
        auto day=w.value("regional").toObject().value(target.date().toString(Qt::ISODate)).toObject();
        auto region=pred.size()==4?pred.at(3).toString():QString();
        auto forecast=day.value(region).toObject();
        auto adjusted=percent(key,previewHour);
        regional->setVisible(!forecast.isEmpty());
        score->setText("Path % uses monthly VOACAP reliability when no regional forecast covers the hour.");
        if(!forecast.isEmpty()){
            int storm=forecast["storm"].toInt();
            int index=forecast["k"].toArray().at(target.time().hour()/3).toInt();
            regional->setText(QString("%1 forecast   •   %2Z   •   %3 latitude K %4   •   A %5   •   SFI %6   •   Daily storm risk %7%")
                .arg(str(day,"source"),target.toString("dd MMM HH"),region).arg(index)
                .arg(day["a"].toInt()).arg(day["sfi"].toInt()).arg(storm));
            score->setText(adjusted>100?"No VOACAP estimate for this hour.":
                QString("Path score   %1%     •     VOACAP %2%   ×   %3% chance of no storm")
                .arg(adjusted).arg(pred.at(2).toArray().at(previewHour).toInt()).arg(100-storm));
        }
        auto solar=epoch(w,"solarAt");
        auto flux=w.contains("fluxAt")?"    •    "+str(w,"fluxSource")+" "+zulu(epoch(w,"fluxAt")):QString();
        weather->setText(weatherLine()+flux+"    •    Monthly SSN "+(w["ssn"].isDouble()?QString::number(w["ssn"].toInt()):"—"));
        sources->setText("WWV "+str(w,"source")+" "+zulu(epoch(w,"wwvAt"))+"    •    Absorption "+zulu(epoch(w,"drapAt"))+
            "    •    SILSO "+(solar?zulu(solar):QString("offline table")));
        QStringList k;
        for(auto v:w["kpHours"].toArray())if(v.isDouble() && k.size()<8)k<<QString::number(v.toDouble(),'f',1);
        auto first=QDateTime::fromSecsSinceEpoch(epoch(w,"at")/10800*10800).toUTC().toString("HH");
        outlook->setText(k.isEmpty()?"No current Kp outlook":("Kp from "+first+"Z, every 3h   "+k.join("  ")+"   /   "+str(w,"outlookSource")+" "+zulu(epoch(w,"outlookAt"))));
        keep->setEnabled(!w["reports"].toArray().isEmpty());
    };
    display();
    auto notify=[=](QString text){
        state->setText(text);state->show();score->hide();
        QTimer::singleShot(5000,state,[=]{state->hide();score->show();});
    };
    connect(keep,&QPushButton::clicked,page,[=]{
        for(auto code:pathInfo["reports"].toArray()){
            propTask(page,"report",Obj{{"code",code}},[=](Obj r){
                if(!r.contains("row"))return;
                auto preview=db.preview("Messages",Rows{r["row"]});
                if(preview.fresh.isEmpty()){notify("Report already in Inbox.");return;}
                auto next=db.state;auto messages=db.rows("Messages");
                messages.prepend(preview.fresh.first());next["Messages"]=messages;
                if(save(next))notify("Report saved in Inbox.");
            });
        }
    });
    auto read=[=](Obj r){
        if(r.contains("paths")){
            auto batch=r["paths"].toObject();
            for(auto it=batch.begin();it!=batch.end();++it)pathValues[it.key()]=it.value();
        }
        if(r.contains("info") || r.contains("paths"))display();
        if(r.contains("error")){notify(str(r,"error"));update->setEnabled(true);}
        if(r.contains("failed")){
            QStringList errors;
            for(auto v:r["failed"].toArray())errors<<v.toString();
            notify(errors.isEmpty()?"Internet update complete.":("Could not update "+errors.join(", ")+". Using available data."));
            update->setEnabled(true);
        }
    };
    connect(update,&QPushButton::clicked,page,[=]{
        update->setEnabled(false);notify("Updating NOAA and SILSO…");
        propTask(page,"update",Obj{{"keys",Rows{key}}},read);
    });
    auto refresh=[=]{
        if(!update->isEnabled() || forecaster)return;
        if(!key.isEmpty() && forecasts())
            propTask(page,"paths",Obj{{"keys",Rows{key}},{"online",false}},read);
        else propTask(page,"info",{},read);
    };
    refresh();
    auto timer=new QTimer(page);
    connect(timer,&QTimer::timeout,page,refresh);timer->start(60000);
}

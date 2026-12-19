// Files are stored in the message itself. Never keep USB paths in the mailbox.
static qint64 fileBytes(const Obj &file) {
    auto data=str(file,"data");
    return (qint64(data.size())/4)*3-(data.endsWith("==")?2:data.endsWith("=")?1:0);
}
static QString fileSizeText(qint64 bytes) {
    if(bytes<1000)return QString::number(bytes)+" B";
    return QString::number(bytes/1000.,'f',1)+" kB";
}
static QString airtime(qint64 bytes) {
    // Use an explicit illustrative payload rate, independent of modem and bandwidth.
    qint64 seconds=(bytes*8+499)/500;
    if(seconds>=3600)return QString("%1 h %2 min").arg(seconds/3600).arg(seconds/60%60);
    if(seconds>=60)return QString("%1 min %2 s").arg(seconds/60).arg(seconds%60);
    return QString::number(seconds)+" s";
}
static QString fileSummary(const Rows &files) {
    QStringList lines;
    for(auto value:files){
        auto file=value.toObject();
        lines<<str(file,"name")+"  ("+fileSizeText(fileBytes(file))+")";
    }
    return lines.join("    •    ");
}
static qint64 totalBytes(const Rows &files){
    qint64 bytes=0;
    for(auto file:files)bytes+=fileBytes(file.toObject());
    return bytes;
}
static QString estimate(qint64 bytes){
    return fileSizeText(bytes)+"    •    ~"+airtime(bytes)+" at 500 bit/s";
}
bool chooseDrive(){
    if(live || !drive.isEmpty())return true;
    drive=QFileDialog::getExistingDirectory(this,"Select practice USB folder",{},
          QFileDialog::ShowDirsOnly|QFileDialog::DontUseNativeDialog);
    return !drive.isEmpty();
}
GatewayList *attachmentList(const Rows &entries){
    auto list=new GatewayList;
    list->setObjectName("attachmentList");
    list->setTextElideMode(Qt::ElideMiddle);
    body->addWidget(list,1);
    for(auto value:entries){
        auto f=value.toObject();
        bool dir=f["folder"].toBool();
        QString prefix=dir?"Folder":f.contains("bytes")?fileSizeText(qint64(f["bytes"].toDouble())):
                           f.contains("data")?fileSizeText(fileBytes(f)):QString("On K4");
        auto item=new QListWidgetItem(prefix+"     "+str(f,"name"),list);
        item->setSizeHint(QSize(0,50));
        if(dir)item->setForeground(QColor("#65d7ff"));
    }
    if(!entries.isEmpty())list->setCurrentRow(0);
    return list;
}
void appendAttachment(Obj draft,Obj file){
    auto files=draft["files"].toArray();
    for(auto value:files){
        if(str(value.toObject(),"name").compare(str(file,"name"),Qt::CaseInsensitive)==0){
            info("That filename is already attached.",[=]{compose(draft);});
            return;
        }
    }
    files.append(file);
    draft["files"]=files;
    compose(draft);
}
void showPicker(Obj draft,Rows entries,QString token,QStringList parts,bool local,QString error={}){
    start("Attach file",[=]{compose(draft);});
    auto tools=line(body);
    auto path=new InboxLine(local?"On K4":"Front USB   /   "+parts.join(" / "),"gold");
    tools->addWidget(path,1);
    if(!parts.isEmpty())button(tools,"Up one level",[=]{
        auto parent=parts;parent.removeLast();browseFiles(draft,parent,token);
    });
    if(!local)button(tools,"Refresh",[=]{browseFiles(draft,parts,token);});
    if(live)button(tools,local?"Front USB":"On K4",[=]{browseFiles(draft,{},"",!local);});
    auto list=attachmentList(entries);
    if(entries.isEmpty()){
        auto note=label(body,error.isEmpty()?(local?"No staged files on the K4.":"No files in this folder."):error,"gold");
        note->setWordWrap(true);
    }
    label(body,"Up to 5 files, 1 MiB each. HF estimates use uncompressed bytes. Speed and retries vary.","dim");
    auto row=line(body);
    auto summary=label(row,"","note",1);
    auto accept=button(row,"Add file",[=]{
        int n=list->currentRow();
        if(n<0 || n>=entries.size())return;
        auto item=entries.at(n).toObject();
        auto name=str(item,"name");
        if(item["folder"].toBool()){
            auto sub=parts;sub.append(name);
            browseFiles(draft,sub,token);
        }else if(local){
            auto result=db.request({{"op","file"},{"name",name}});
            if(!result["ok"].toBool())info("Cannot attach file. Limit 1 MiB.",[=]{compose(draft);});
            else appendAttachment(draft,{{"name",name},{"data",str(result,"data")}});
        }else{
            request({{"action","attach"},{"token",token},{"parts",Rows::fromStringList(parts)},
                     {"file",name},{"stamp",str(item,"stamp")}},
                    [=](Obj file){appendAttachment(draft,file);},
                    [=](QString reason){showPicker(draft,{},"",{},false,reason);});
        }
    },"primary");
    auto update=[=](int n){
        auto f=n>=0?entries.at(n).toObject():Obj{};
        bool dir=f["folder"].toBool();
        auto bytes=qint64(f["bytes"].toDouble());
        accept->setText(dir?"Open folder":"Add file");
        accept->setEnabled(n>=0 && bytes<=1048576);
        summary->setText(n<0 || dir || local?"":bytes>1048576?"Over 1 MiB. Choose a smaller file.":
                         "Selected file    •    "+estimate(bytes));
    };
    connect(list,&QListWidget::currentRowChanged,page,update);
    update(list->currentRow());
}
void browseFiles(Obj draft,QStringList parts={},QString token={},bool local=false){
    if(local){
        Rows entries;
        for(auto name:db.request({{"op","list"}})["names"].toArray())entries.append(Obj{{"name",name}});
        showPicker(draft,entries,"",{},true);
        return;
    }
    request({{"action","browse"},{"parts",Rows::fromStringList(parts)},{"token",token}},
            [=](Obj reply){showPicker(draft,reply["entries"].toArray(),str(reply,"token"),parts,false);},
            [=](QString reason){showPicker(draft,{},"",{},false,reason);});
}
// Review draft attachments for removal, or export one file from a stored message.
void attachmentView(Obj message,bool editing){
    auto files=message["files"].toArray();
    auto back=[=]{if(editing)compose(message);else detail(message);};
    start("Attachments",back);
    auto list=attachmentList(files);
    if(editing){
        label(body,"All files    •    "+estimate(totalBytes(files)),"gold");
        label(body,"HF estimate before compression. Message text, link setup and retries are extra.","dim");
        button(body,"Remove selected",[=]{
            int n=list->currentRow();
            if(n<0)return;
            auto copy=message;auto keep=files;keep.removeAt(n);copy["files"]=keep;
            compose(copy);
        });
    }else{
        label(body,"Save one file to Front USB / K4-Pat / Attachments. Existing files are kept.","dim");
        button(body,"Save to USB",[=]{
            int n=list->currentRow();
            if(n<0 || !chooseDrive())return;
            auto file=files.at(n).toObject();
            auto failed=[=](QString why){info("USB save stopped\n"+why,back);};
            request({{"action","attachmentDrive"}},[=](Obj driveInfo){
                request({{"action","saveFile"},{"token",str(driveInfo,"token")},{"file",file}},
                        [=](Obj result){
                            info("Saved and verified\nK4-Pat/Attachments/"+str(result,"file")+
                                 (drive.isEmpty()?"\nSafe to remove the drive.":"\nEject removable media using the OS."),back);
                        },failed);
            },failed);
        },"primary");
    }
}

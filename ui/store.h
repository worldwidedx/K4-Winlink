#pragma once
#include <QtCore>
#ifdef Q_OS_UNIX
#include <unistd.h>
#endif

using Obj = QJsonObject;
using Rows = QJsonArray;
inline QString uid() { return QUuid::createUuid().toString(QUuid::WithoutBraces); }
inline QString utc() { return QDateTime::currentDateTimeUtc().toString("yyyy-MM-dd HH:mm:ss"); }
inline QString str(const Obj &o, const QString &key) { return o.value(key).toString(); }

inline Obj mail(QString folder, QString from, QString to, QString subject, QString body) {
    return {{"id",uid()},{"time",utc()},{"folder",folder},{"from",from},{"to",to},
            {"cc",""},{"subject",subject},{"body",body},{"files",Rows{}}};
}
inline Obj logEntry(QString station, QString mode, QString status, QString body) {
    return {{"id",uid()},{"time",utc()},{"station",station},{"mode",mode},{"status",status},{"body",body}};
}
inline Rows subset(const Rows &rows, const QString &folder) {
    Rows result;
    for(auto v:rows) if(folder.isEmpty() || str(v.toObject(),"folder")==folder) result.append(v);
    return result;
}
// The stock KUI process owns the display. Run all Winlink workers as k4user.
// A panel already running as that account needs no privilege change.
inline void startWorker(QProcess *proc,const QString &program,QStringList args) {
    QProcessEnvironment env;
    env.insert("PATH","/usr/bin:/bin");
    env.insert("HOME","/var/local/k4-pat/engine");
    env.insert("GOMAXPROCS","2");
    proc->setProcessEnvironment(env);
#ifdef Q_OS_UNIX
    if(geteuid()==0){
        QStringList drop{"--reuid=k4user","--regid=k4user","--clear-groups","--no-new-privs",program};
        proc->start("/usr/bin/setpriv",drop+args);
        return;
    }
#endif
    proc->start(program,args);
}
struct Store {
    QString path,error;
    QLockFile lock;
    Obj state;
    QScopedPointer<QProcess> worker;
    Obj request(const Obj &req) {
        if(!worker || worker->state()!=QProcess::Running)return {};
        QByteArray data=QJsonDocument(req).toJson(QJsonDocument::Compact)+'\n';
        bool sent=worker->write(data)==data.size();
        data.fill(0);
        QElapsedTimer timer;timer.start();
        while(sent && !worker->canReadLine() && timer.elapsed()<5000)
            sent=worker->waitForReadyRead(5000-int(timer.elapsed()));
        if(!sent || !worker->canReadLine()){
            worker->kill();
            error="Mailbox worker stopped. Reopen Winlink.";
            return {};
        }
        return QJsonDocument::fromJson(worker->readLine()).object();
    }
    ~Store(){
        if(worker){worker->closeWriteChannel();worker->waitForFinished(1000);}
    }
    Store(const QString &dir,bool live=false,QString engine="/opt/k4-pat/k4-engine"):path(dir+"/mail.json"),lock(path+".lock") {
        if(live) {
            worker.reset(new QProcess);
            worker->setWorkingDirectory(QFileInfo(dir).absolutePath());
            startWorker(worker.data(),engine,{"--panel"});
            if(!worker->waitForStarted(3000)){error="Cannot start the mailbox worker.";return;}
            auto reply=request({{"op","open"}});
            if(!reply["ok"].toBool()){error="Mailbox in use or unavailable. Close the other display first.";return;}
            if(reply.contains("mail")){
                state=reply["mail"].toObject();
                if(!state["Messages"].isArray() || !state["Logs"].isArray())
                    error="Cannot read local mailbox. Existing data left untouched.";
                return;
            }
            if(!save({{"Messages",Rows{}},{"Logs",Rows{}},{"call",""},
                      {"grid",""},{"mode","ARDOP"}}))
                error="Cannot initialize the Pat mailbox.";
            return;
        }
        if(!QDir().mkpath(dir) || !lock.tryLock()) { error="Mailbox in use or unavailable. Close the other display first."; return; }
        QFile file(path);
        if(file.exists()) {
            if(file.open(QIODevice::ReadOnly)) state=QJsonDocument::fromJson(file.readAll()).object();
            if(!state["Messages"].isArray() || !state["Logs"].isArray())
                error="Cannot read local mailbox. Existing data left untouched.";
            return;
        }
        Rows initial{
            mail("Inbox","N0ABC","N0PAT","Evening net check-in","The net starts at 19:00 local on 40 meters.\n\nPlease send your location and station status before the net. I will relay the check-ins to net control.\n\n73, Alex"),
            mail("Inbox","N0XYZ","N0PAT","Field site coordinates","We are set up at the north end of the park. Grid CN87."),
            mail("Inbox","N0EMS","N0PAT","Shelter supply request","Please confirm the number of spare battery packs available."),
            mail("Drafts","N0PAT","N0ABC","Station report","Operating from the field site on battery power.")};
        Obj demo{{"Messages",initial},{"Logs",Rows{logEntry("N0ABC","ARDOP","Practice","Connected at 500 Hz\nMailbox checked\nDisconnected")}},
                 {"call","N0PAT"},{"grid","CN87"},{"mode","ARDOP"}};
        if(!save(demo)) error="Cannot initialize mailbox.";
    }
    bool save(const Obj &next) {
        if(!error.isEmpty()) return false;
        if(worker){
            if(!request({{"op","save"},{"mail",next}})["ok"].toBool())return false;
            state=next;
            return true;
        }
        QSaveFile file(path);
        QByteArray data=QJsonDocument(next).toJson(QJsonDocument::Compact);
        if(!file.open(QIODevice::WriteOnly)) return false;
        file.setPermissions(QFileDevice::ReadOwner|QFileDevice::WriteOwner);
        if(file.write(data)!=data.size() || !file.commit()) return false;
        state=next;
        return true;
    }
    Rows rows(const QString &kind) const { return state[kind].toArray(); }
    static Rows without(const Rows &all,const Rows &selected) {
        QSet<QString> ids;
        for(auto v:selected) ids.insert(str(v.toObject(),"id"));
        Rows result;
        for(auto v:all) if(!ids.contains(str(v.toObject(),"id"))) result.append(v);
        return result;
    }
    static QString restoreFolder(const Obj &item){
        const auto from=str(item,"trashFrom");
        // Never requeue a message by restoring it. Old backups may lack an origin.
        if(from=="Outbox")return "Drafts";
        if(from=="Drafts" || from=="Sent")return from;
        return "Inbox";
    }
    static Rows moveTrash(const Rows &all,const Rows &selected,bool restore){
        QSet<QString> ids;
        for(auto v:selected)ids.insert(str(v.toObject(),"id"));
        Rows result;
        for(auto v:all){
            auto item=v.toObject();
            if(ids.contains(str(item,"id")) && (str(item,"folder")=="Trash")==restore){
                if(restore){
                    item["folder"]=restoreFolder(item);
                    item.remove("trashFrom");
                }else{
                    item["trashFrom"]=str(item,"folder");
                    item["folder"]="Trash";
                }
            }
            result.append(item);
        }
        return result;
    }
    struct Preview { Rows fresh; int duplicates=0, conflicts=0, held=0; };
    Preview preview(QString kind,Rows incoming) const {
        Preview p;
        QHash<QString,Obj> existing;
        for(auto v:rows(kind)) existing.insert(str(v.toObject(),"id"),v.toObject());
        for(auto v:incoming) {
            Obj item=v.toObject();
            QString id=str(item,"id");
            bool hold=str(item,"folder")=="Outbox";
            Obj original=item;
            if(hold) item["folder"]="Drafts";
            if(existing.contains(id)) {
                // Opening an Inbox item must not cause a conflict on recovery or USB import.
                auto local=existing.value(id);
                if(kind=="Messages" && str(item,"folder")=="Inbox"){
                    // A retry of a received message must leave a local deletion in Trash.
                    if(str(local,"folder")=="Trash" && str(local,"trashFrom")=="Inbox"){
                        local["folder"]="Inbox";
                        local.remove("trashFrom");
                    }
                    local.remove("read");
                    item.remove("read");
                }
                if(local==item || local==original) ++p.duplicates;
                else ++p.conflicts;
            } else {
                p.fresh.append(item);
                if(hold) ++p.held;
                existing.insert(id,item);
            }
        }
        return p;
    }
};

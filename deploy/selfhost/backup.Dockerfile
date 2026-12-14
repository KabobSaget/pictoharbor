# Nightly backups: PostgreSQL dump + photo copy to the Synology share mounted at /backup.
FROM postgres:19-alpine
RUN apk add --no-cache rclone tzdata
COPY backup.sh /usr/local/bin/backup.sh
RUN chmod +x /usr/local/bin/backup.sh
# Runs as root so it can write to the NAS share however it is mounted.
CMD ["/usr/local/bin/backup.sh", "--daily"]

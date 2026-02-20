FROM nginx:1.27-alpine

# Remove default config
RUN rm /etc/nginx/conf.d/default.conf /etc/nginx/nginx.conf

# Copy custom config (uses envsubst for ${DOMAIN})
COPY nginx.conf /etc/nginx/templates/nginx.conf.template

# Copy frontend static files (injected at build time from frontend stage)
# This is done via docker-compose volume mount instead

EXPOSE 80 443

# envsubst replaces ${DOMAIN} in config, then starts nginx
CMD ["/bin/sh", "-c", "envsubst '${DOMAIN}' < /etc/nginx/templates/nginx.conf.template > /etc/nginx/nginx.conf && nginx -g 'daemon off;'"]
